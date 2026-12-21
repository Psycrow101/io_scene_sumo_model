from enum import IntEnum


class SlPlatform(IntEnum):
    Win32   = 34
    Android = 39
    Win64   = 46


class SlResourceType(IntEnum):
    SlAnim        = 0x0a8f3129
    SlMaterial2   = 0x0109c979
    SlModel       = 0x031912ca
    SlSkeleton    = 0x00b85a11
    SlOldSkeleton = 0x40fea5f2
    SlTexture     = 0x0c82d1d6


class SlRelocationType(IntEnum):
    Pointer      = 0
    Null         = 1
    Resource     = 2
    ResourcePair = 3
    GpuPointer   = 16
