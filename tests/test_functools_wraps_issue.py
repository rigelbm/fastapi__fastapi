"""
Tests for additional functools.wraps scenarios beyond the combined partial cases.

This test file adds coverage for edge cases with multiple wrapping layers,
async callable classes, and various decorator orderings.
"""
from functools import wraps, partial
from typing import AsyncGenerator

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient


app = FastAPI()


# Sync wrapper decorator that just passes through
def sync_wrapper(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        return func(*args, **kwargs)

    return wrapper


# Async wrapper decorator
def async_wrapper(func):
    @wraps(func)
    async def wrapper(*args, **kwargs):
        result = func(*args, **kwargs)
        # Await if result is a coroutine
        if hasattr(result, '__await__'):
            result = await result
        return result

    return wrapper


# Test 1: Multiple wrapping layers - async wrapper on sync function
@async_wrapper
def multi_wrapped() -> str:
    return "multi"


@app.get("/multi-wrapped/")
async def endpoint_multi(value: str = Depends(multi_wrapped)):
    return value


# Test 2: Async callable class with sync wrapper then partial
class AsyncCallable:
    async def __call__(self, value: str) -> str:
        return value


async_callable_inst = AsyncCallable()
wrapped_async_callable = sync_wrapper(async_callable_inst)
partial_wrapped_async_callable = partial(wrapped_async_callable, "async_callable")


@app.get("/wrapped-async-callable/")
async def endpoint_async_callable(value: str = Depends(partial_wrapped_async_callable)):
    return value


# Test 3: Async generator callable class with wrapper and partial
class AsyncGenCallable:
    async def __call__(self, value: str) -> AsyncGenerator:
        yield value


async_gen_callable_inst = AsyncGenCallable()
wrapped_async_gen_callable = sync_wrapper(async_gen_callable_inst)
partial_wrapped_async_gen_callable = partial(wrapped_async_gen_callable, "async_gen_callable")


@app.get("/wrapped-async-gen-callable/")
async def endpoint_async_gen_callable(value: str = Depends(partial_wrapped_async_gen_callable)):
    return value


# Test 4: Endpoint using partial wrapped in async decorator
def endpoint_func():
    return "partial_endpoint"


partial_endpoint = partial(endpoint_func)
wrapped_partial_endpoint = async_wrapper(partial_endpoint)


app.get("/wrapped-partial-endpoint/")(wrapped_partial_endpoint)


client = TestClient(app)


def test_multi_wrapped():
    """Test multiple wrapping layers."""
    response = client.get("/multi-wrapped/")
    assert response.status_code == 200, response.text
    assert response.json() == "multi"


def test_wrapped_async_callable():
    """Test async callable class with sync wrapper then partial."""
    response = client.get("/wrapped-async-callable/")
    assert response.status_code == 200, response.text
    assert response.json() == "async_callable"


def test_wrapped_async_gen_callable():
    """Test async generator callable class with wrapper and partial."""
    response = client.get("/wrapped-async-gen-callable/")
    assert response.status_code == 200, response.text
    assert response.json() == "async_gen_callable"


def test_wrapped_partial_endpoint():
    """Test endpoint using partial wrapped in async decorator."""
    response = client.get("/wrapped-partial-endpoint/")
    assert response.status_code == 200, response.text
    assert response.json() == "partial_endpoint"
