"""Helpers that the definition scripts of the craft share."""

from __future__ import annotations

from typing import Any, cast

import hydrosandbox as hs


def sited[T](obj: T, site: str) -> T:
    """`obj` made again from its document, with each `declared_at` set to `site`: a line of a
    file of this machine means nothing in a saved project. `site` is a path in the repository,
    the definition script."""

    def replaced(value: object) -> object:
        if isinstance(value, dict):
            record = cast(dict[str, object], value)
            return {
                key: site if key == "declared_at" else replaced(item)
                for key, item in record.items()
            }
        if isinstance(value, list):
            return [replaced(item) for item in cast(list[object], value)]
        return value

    return cast(T, hs.from_document(cast(dict[str, Any], replaced(hs.to_document(obj)))))
