from io import BytesIO
import struct
from typing import BinaryIO


class BinaryReader:
    """Little- or big-endian binary stream reader for Unity Addressables catalogs."""

    def __init__(self, data: bytes | BinaryIO, big_endian: bool = False):
        self.stream: BinaryIO = BytesIO(data) if isinstance(data, (bytes, bytearray)) else data
        self.endian = ">" if big_endian else "<"

    @property
    def pos(self) -> int:
        return self.stream.tell()

    @pos.setter
    def pos(self, value: int) -> None:
        self.stream.seek(value)

    def read(self, n: int) -> bytes:
        return self.stream.read(n)

    @property
    def u8(self) -> int:
        return struct.unpack(f"{self.endian}B", self.read(1))[0]

    @property
    def u16(self) -> int:
        return struct.unpack(f"{self.endian}H", self.read(2))[0]

    @property
    def i32(self) -> int:
        return struct.unpack(f"{self.endian}i", self.read(4))[0]

    @property
    def u32(self) -> int:
        return struct.unpack(f"{self.endian}I", self.read(4))[0]

    def string(self, length: int, encoding: str = "utf-8") -> str:
        return self.read(length).decode(encoding, errors="replace")
