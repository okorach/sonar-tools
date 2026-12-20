#
# sonar-tools
# Copyright (C) 2024-2026 Olivier Korach
# mailto:olivier.korach AT gmail DOT com
#
# This program is free software; you can redistribute it and/or
# modify it under the terms of the GNU Lesser General Public
# License as published by the Free Software Foundation; either
# version 3 of the License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU
# Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with this program; if not, write to the Free Software Foundation,
# Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA.
#

"""Cache manager"""

from __future__ import annotations

from threading import Lock
from typing import TYPE_CHECKING, Any, Optional

import sonar.logging as log

if TYPE_CHECKING:
    from sonar.platform import Platform
    from sonar.sqobject import SqObject


class Cache(object):
    """Abstract cache implementation"""

    def __init__(self) -> None:
        """Constructor"""
        self.objects: dict[int, SqObject] = {}
        self.objects_by_platform: dict[str, dict[int, SqObject]] = {}
        self.object_class: Optional[Any] = None
        self.lock = Lock()
        self.complete: dict[str, bool] = {}  # Whether the cache is complete for a given platform (all objects have been loaded)

    def __len__(self) -> int:
        """Returns size of cache"""
        return len(self.objects)

    def __str__(self) -> str:
        """string repr of Cache"""
        return "'undefined class' cache" if not self.object_class else f"'{self.object_class.__name__}' cache"

    def set_class(self, object_class: object) -> None:
        """Defines the class the cache is for"""
        self.object_class = object_class

    def contents(self) -> str:
        """Returns the cache contents as a string"""
        return ", ".join([str(o) for o in self.objects.values()])

    def put(self, obj: SqObject) -> SqObject:
        """Add an object in cache if not already present"""
        with self.lock:
            h = hash(obj)
            if h not in self.objects:
                self.objects[h] = obj
                url = obj.endpoint.local_url
                if url not in self.objects_by_platform:
                    self.objects_by_platform[url] = {}
                self.objects_by_platform[url]["|".join(str(e) for e in obj.hash_object())] = obj
        return self.objects[h]

    def get(self, *args: Any) -> Optional[SqObject]:
        """Gets an object from the cache"""
        # log.debug("GET %s: %s", self, self.contents())
        return self.objects.get(hash(args), None)

    def pop(self, obj: object) -> Optional[SqObject]:
        """Pops an object from the cache"""
        with self.lock:
            o = self.objects.pop(hash(obj), None)
            url = obj.endpoint.local_url
            if url in self.objects_by_platform:
                self.objects_by_platform[url].pop("|".join(str(e) for e in obj.hash_object()), None)
        return o

    def values(self) -> list[SqObject]:
        """Returns the values of the cache"""
        return list(self.objects.values())

    def keys(self) -> list[str]:
        """Returns the keys of the cache"""
        return list(self.objects.keys())

    def items(self) -> dict[int, SqObject]:
        """Returns the items of the cache"""
        return self.objects.items()

    def clear(self, endpoint: Optional[Platform] = None) -> None:
        """Clears a cache"""
        # log.info("Clearing %s", self)
        with self.lock:
            if endpoint:
                for o_hash, o in self.objects.copy().items():
                    if o.endpoint is endpoint:
                        self.objects.pop(o_hash)
                self.objects_by_platform.pop(endpoint.local_url, None)
                self.complete.pop(endpoint.local_url, None)
            else:
                self.objects = {}
                self.objects_by_platform = {}
                self.complete = {}

    def from_platform(self, endpoint: Platform) -> dict[str, SqObject]:
        """Returns the objects from the cache for a given platform"""
        with self.lock:
            return self.objects_by_platform.get(endpoint.local_url, {})

    def set_complete(self, endpoint: Platform, is_complete: bool) -> None:
        """Marks the cache as complete"""
        with self.lock:
            self.complete[endpoint.local_url] = is_complete
        log.info("%s for %s (%d rules) is complete: %s", self, endpoint.local_url, len(self.from_platform(endpoint)), is_complete)

    def is_complete(self, endpoint: Platform) -> bool:
        """Returns whether the cache is complete for a given platform"""
        return self.complete.get(endpoint.local_url, False)
