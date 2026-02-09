import inspect
import sys
from dataclasses import dataclass, field
from functools import cached_property, partial
from typing import Any, Callable, List, Optional, Sequence, Union

from fastapi._compat import ModelField
from fastapi.security.base import SecurityBase
from fastapi.types import DependencyCacheKey
from typing_extensions import Literal

if sys.version_info >= (3, 13):  # pragma: no cover
    from inspect import iscoroutinefunction
else:  # pragma: no cover
    from asyncio import iscoroutinefunction


def _unwrap_partial(obj: Any) -> Any:
    while isinstance(obj, partial):
        obj = obj.func
    return obj


def _iter_wrapped_callables(obj: Any):
    """
    Yield the callable and any objects in its ``__wrapped__`` chain.

    This intentionally does *not* use ``inspect.unwrap()``, because that would only
    return the innermost wrapped object, and FastAPI needs to understand whether
    *any* layer is async/generator based (e.g. an async wrapper created with
    ``functools.wraps`` around a sync function).
    """
    seen: set[int] = set()
    while True:
        obj = _unwrap_partial(obj)
        obj_id = id(obj)
        if obj_id in seen:
            return
        seen.add(obj_id)
        yield obj
        wrapped = getattr(obj, "__wrapped__", None)
        if wrapped is None:
            return
        obj = wrapped


@dataclass
class SecurityRequirement:
    security_scheme: SecurityBase
    scopes: Optional[Sequence[str]] = None


@dataclass
class Dependant:
    path_params: List[ModelField] = field(default_factory=list)
    query_params: List[ModelField] = field(default_factory=list)
    header_params: List[ModelField] = field(default_factory=list)
    cookie_params: List[ModelField] = field(default_factory=list)
    body_params: List[ModelField] = field(default_factory=list)
    dependencies: List["Dependant"] = field(default_factory=list)
    security_requirements: List[SecurityRequirement] = field(default_factory=list)
    name: Optional[str] = None
    call: Optional[Callable[..., Any]] = None
    request_param_name: Optional[str] = None
    websocket_param_name: Optional[str] = None
    http_connection_param_name: Optional[str] = None
    response_param_name: Optional[str] = None
    background_tasks_param_name: Optional[str] = None
    security_scopes_param_name: Optional[str] = None
    own_oauth_scopes: Optional[List[str]] = None
    parent_oauth_scopes: Optional[List[str]] = None
    use_cache: bool = True
    path: Optional[str] = None
    scope: Union[Literal["function", "request"], None] = None

    @cached_property
    def oauth_scopes(self) -> List[str]:
        scopes = self.parent_oauth_scopes.copy() if self.parent_oauth_scopes else []
        # This doesn't use a set to preserve order, just in case
        for scope in self.own_oauth_scopes or []:
            if scope not in scopes:
                scopes.append(scope)
        return scopes

    @cached_property
    def cache_key(self) -> DependencyCacheKey:
        scopes_for_cache = (
            tuple(sorted(set(self.oauth_scopes or []))) if self._uses_scopes else ()
        )
        return (
            self.call,
            scopes_for_cache,
            self.computed_scope or "",
        )

    @cached_property
    def _uses_scopes(self) -> bool:
        if self.own_oauth_scopes:
            return True
        if self.security_scopes_param_name is not None:
            return True
        for sub_dep in self.dependencies:
            if sub_dep._uses_scopes:
                return True
        return False

    @cached_property
    def _unwrapped_call(self) -> Any:
        if self.call is None:
            return self.call  # pragma: no cover
        # NOTE: We intentionally do not unwrap the ``__wrapped__`` chain (as created
        # by ``functools.wraps``). Execution mode (sync vs async) must be detected
        # based on the actual callable that will run (the outer wrapper), and in
        # some cases also based on any wrapped functions (e.g. a sync wrapper
        # returning a coroutine from an async wrapped function).
        return _unwrap_partial(self.call)

    @cached_property
    def is_gen_callable(self) -> bool:
        # If there's any coroutine layer, it must be treated as async instead of a
        # generator dependency.
        if self.is_coroutine_callable:
            return False
        call = self._unwrapped_call
        if inspect.isroutine(call):
            return any(inspect.isgeneratorfunction(c) for c in _iter_wrapped_callables(call))
        dunder_call = getattr(call, "__call__", None)  # noqa: B004
        if dunder_call is None:
            return False
        dunder_call = _unwrap_partial(dunder_call)
        return any(inspect.isgeneratorfunction(c) for c in _iter_wrapped_callables(dunder_call))

    @cached_property
    def is_async_gen_callable(self) -> bool:
        # If there's any coroutine layer, it must be treated as async instead of an
        # async-generator dependency.
        if self.is_coroutine_callable:
            return False
        call = self._unwrapped_call
        if inspect.isroutine(call):
            return any(inspect.isasyncgenfunction(c) for c in _iter_wrapped_callables(call))
        dunder_call = getattr(call, "__call__", None)  # noqa: B004
        if dunder_call is None:
            return False
        dunder_call = _unwrap_partial(dunder_call)
        return any(inspect.isasyncgenfunction(c) for c in _iter_wrapped_callables(dunder_call))

    @cached_property
    def is_coroutine_callable(self) -> bool:
        # If either the original callable OR any wrapper in a ``__wrapped__`` chain
        # is async, we should treat this callable as async.
        call = self._unwrapped_call
        if inspect.isroutine(call):
            return any(iscoroutinefunction(c) for c in _iter_wrapped_callables(call))
        if inspect.isclass(call):
            return False
        dunder_call = getattr(call, "__call__", None)  # noqa: B004
        if dunder_call is None:
            return False
        dunder_call = _unwrap_partial(dunder_call)
        return any(iscoroutinefunction(c) for c in _iter_wrapped_callables(dunder_call))

    @cached_property
    def computed_scope(self) -> Union[str, None]:
        if self.scope:
            return self.scope
        if self.is_gen_callable or self.is_async_gen_callable:
            return "request"
        return None
