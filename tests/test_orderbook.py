from decimal import Decimal
from zlib import crc32

import pytest

from app.market.orderbook import SYMBOL, BookError, OrderBook


def test_xautusd_book_sequence_and_checksum() -> None:
    assert SYMBOL == "XAUTUSD"
    book = OrderBook()
    snapshot = {
        "action": "snapshot",
        "seq": 10,
        "a": [["3001.0", "10"]],
        "b": [["3000.0", "30"]],
        "cs": crc32(b"3001.0:10|3000.0:30"),
    }
    quote = book.apply(snapshot)
    assert quote.bid == Decimal("3000.0")
    assert quote.ask == Decimal("3001.0")

    with pytest.raises(BookError, match="Nonconsecutive"):
        book.apply(snapshot | {"action": "update", "seq": 12})

    with pytest.raises(BookError, match="checksum"):
        book.apply(snapshot | {"action": "update", "seq": 11, "cs": 0})
