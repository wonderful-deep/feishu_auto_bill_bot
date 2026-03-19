from app.security.rate_limit import SlidingWindowLimiter


def test_limiter_blocks_when_over_limit():
    limiter = SlidingWindowLimiter(limit_per_minute=2)
    assert limiter.allow("k")
    assert limiter.allow("k")
    assert not limiter.allow("k")

