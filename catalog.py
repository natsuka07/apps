from base64 import b64decode
from io import BytesIO
import json
from typing import IO, Any

from binary_reader import BinaryReader


class Catalog:
    """Parses Unity Addressables catalog.json to map bundle filenames to asset paths."""

    def __init__(self, file: IO[bytes] | IO[str]):
        data = json.load(file)

        self.buckets: list[dict[str, Any]] = []
        reader = BinaryReader(BytesIO(b64decode(data["m_BucketDataString"])), False)
        for _ in range(reader.u32):
            offset = reader.i32
            count = reader.i32
            self.buckets.append({"offset": offset, "entries": [reader.i32 for _ in range(count)]})

        self.keys: list[Any] = []
        reader = BinaryReader(BytesIO(b64decode(data["m_KeyDataString"])), False)
        for _ in range(reader.u32):
            self.keys.append(self.read_object(reader))

        eds = BinaryReader(BytesIO(b64decode(data["m_EntryDataString"])), False)
        xds = BinaryReader(BytesIO(b64decode(data["m_ExtraDataString"])), False)
        iids = data["m_InternalIds"]
        pids = data["m_ProviderIds"]
        rtps = data["m_resourceTypes"]

        self.entries: list[dict[str, Any]] = []
        for _ in range(eds.u32):
            internal_id = eds.i32
            provider_index = eds.i32
            dependency_key_index = eds.i32
            dep_hash = eds.i32
            data_index = eds.i32
            primary_key = eds.i32
            resource_type = eds.i32
            obj = None
            if data_index >= 0:
                xds.pos = data_index
                obj = self.read_object(xds)
            self.entries.append(
                {
                    "internalId": iids[internal_id],
                    "provider": pids[provider_index],
                    "dependencyKey": None if dependency_key_index < 0 else self.keys[dependency_key_index],
                    "depHash": dep_hash,
                    "primaryKey": self.keys[primary_key],
                    "resourceType": rtps[resource_type],
                    "data": obj,
                    "keys": [],
                }
            )

        for bucket, key in zip(self.buckets, self.keys):
            for entry_idx in bucket["entries"]:
                self.entries[entry_idx]["keys"].append(key)

        self.fname_map: dict[str, str] = {}
        for entry in self.entries:
            pk = entry["primaryKey"]
            dk = entry["dependencyKey"]
            if isinstance(pk, str) and isinstance(dk, str):
                self.fname_map[dk] = pk

    @classmethod
    def read_object(cls, reader: BinaryReader) -> Any:
        obj_type = reader.u8
        if obj_type == 0:  # ASCII / UTF-8 string
            return reader.string(reader.u32, "utf-8")
        if obj_type == 1:  # UTF-16 string
            return reader.string(reader.u32, "utf-16-le")
        if obj_type == 2:  # u16
            return reader.u16
        if obj_type == 3:  # u32
            return reader.u32
        if obj_type == 4:  # i32
            return reader.i32
        if obj_type == 7:  # JSON object
            return {
                "assembly_name": reader.string(reader.u8, "utf-8"),
                "class_name": reader.string(reader.u8, "utf-8"),
                "json": json.loads(reader.string(reader.i32, "utf-16-le")),
            }
        raise RuntimeError(f"Unsupported catalog object type: {obj_type}")
