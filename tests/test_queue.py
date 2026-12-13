def test_fifo_order(queue):
    queue.push({"n": 1})
    queue.push({"n": 2})
    assert queue.size() == 2
    assert queue.pop(timeout=1) == {"n": 1}
    assert queue.pop(timeout=1) == {"n": 2}


def test_pop_on_empty_queue_returns_none(queue):
    assert queue.pop(timeout=1) is None
    assert queue.size() == 0
