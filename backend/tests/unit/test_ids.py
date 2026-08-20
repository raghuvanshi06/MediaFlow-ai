from __future__ import annotations

from mediaflow.core.ids import ULID_LENGTH, is_valid, new_id


def test_ids_are_valid_and_unique() -> None:
    ids = {new_id() for _ in range(2000)}
    assert len(ids) == 2000
    assert all(len(value) == ULID_LENGTH and is_valid(value) for value in ids)


def test_ids_sort_by_creation_time() -> None:
    earlier, later = new_id(), new_id()
    assert earlier[:10] <= later[:10]


def test_invalid_values_are_rejected() -> None:
    assert not is_valid("too-short")
    assert not is_valid("U" * ULID_LENGTH)  # U is not in the Crockford alphabet
