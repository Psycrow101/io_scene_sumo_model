import math
import struct
from typing import Dict, List, Tuple

from .sl_anim import SlAnim

# Quaternion "smallest 3" constants.
# 15-bit components are mapped from [0, 32767] onto [-1/sqrt(2), +1/sqrt(2)].
QUAT_SCALE = 23169.77
QUAT_OFFSET = QUAT_SCALE / 1.414214

# Float bias per exponent bit count (indexed by the 4-bit exponent field).
# Mirrors SlLib's SlUtil.ExponentBiasTable.
_EXPONENT_BIAS = (0x80, 0x7f, 0x7e, 0x7c, 0x78, 0x70, 0x60, 0x40, 0x0, -0x80, -0x180)


def decompress_smallest3(data: bytes, offset: int) -> Tuple[float, float, float, float]:
    """Decompress a 6 byte "smallest 3" quaternion.

    Returns the quaternion in Blender's (w, x, y, z) order, i.e. scalar first.
    The game stores System.Numerics.Quaternion (X, Y, Z, W), so the components
    are converted from (X, Y, Z, W) to (W, X, Y, Z).
    """
    v = int.from_bytes(data[offset + 2:offset + 6], "big") & 0xffffffff
    x = int.from_bytes(data[offset:offset + 2], "big") & 0x7fff
    y = (v >> 17) & 0x7fff
    z = (v >> 2) & 0x7fff

    x = (x - QUAT_OFFSET) / QUAT_SCALE
    y = (y - QUAT_OFFSET) / QUAT_SCALE
    z = (z - QUAT_OFFSET) / QUAT_SCALE
    w = math.sqrt(max(0.0, 1.0 - (x * x + y * y + z * z)))

    # Swizzle selects which of the game's (X, Y, Z, W) components is the
    # reconstructed one. Reorder from (X, Y, Z, W) to Blender (W, X, Y, Z).
    swizzle = v & 3
    if swizzle == 0:   # game (w, x, y, z) -> (z, w, x, y)
        return (z, w, x, y)
    if swizzle == 1:   # game (x, w, y, z) -> (z, x, w, y)
        return (z, x, w, y)
    if swizzle == 2:   # game (x, y, w, z) -> (z, x, y, w)
        return (z, x, y, w)
    return (w, x, y, z)  # swizzle == 3: game (x, y, z, w) -> (w, x, y, z)


def decompress_value_bit_packed(header: int, data: bytes, offset: List[int]) -> float:
    """Decompress a single bit-packed float.

    ``offset`` is a mutable bit offset (a one element list), shared across a
    whole bit stream. The field order in the stream is sign, exponent, mantissa
    (MSB-first) - the ordering the game actually uses (the opposite of what
    SlLib's active implementation assumes).
    """
    num_sign = (header >> 31) & 1
    num_exp = (header >> 27) & 0xf
    num_mant = (header >> 22) & 0x1f

    byte_off = offset[0] >> 3
    bit_off = offset[0] & 7

    def read_bits(num: int) -> int:
        nonlocal byte_off, bit_off
        value = 0
        for _ in range(num):
            value = (value << 1) | ((data[byte_off] >> (7 - bit_off)) & 1)
            bit_off += 1
            if bit_off == 8:
                bit_off = 0
                byte_off += 1
        return value

    sign = read_bits(num_sign)
    exponent = read_bits(num_exp)
    significant = read_bits(num_mant)
    offset[0] += num_sign + num_exp + num_mant

    if num_exp == 0:
        if num_mant == 0:
            return 0.0
        mantissa = (1 << num_mant) - 1
        if num_sign == 0:
            return significant / mantissa
        value = significant - (1 << num_mant) if sign else significant
        return value / mantissa

    exponent += _EXPONENT_BIAS[num_exp]
    if num_mant < 0x18:
        significant <<= 0x17 - num_mant
    else:
        significant >>= num_mant - 0x17

    if exponent < 0:
        return 0.0
    if exponent > 0xff:
        exponent = 0xff
        significant = 0x7fffff

    bits = (significant | (sign << 31) | (exponent << 23)) & 0xffffffff
    return struct.unpack("<f", struct.pack("<I", bits))[0]


def _decode_vec3(header: int, data: bytes, offset: List[int]) -> Tuple[float, float, float]:
    components = []
    for i in range(3):
        components.append(decompress_value_bit_packed((header << (10 * i)) & 0xffffffff, data, offset))
    return tuple(components)


def _iter_mask_frames(leaf_data: bytes, mask_off: int, frames: int):
    """Yield 0-based frame indices whose mask bit is set (MSB-first).

    Reads exactly ``ceil(frames / 8)`` bytes, so it never over-reads the mask
    block (unlike a "remaining bits" loop that can read one byte too far).
    """
    for k in range(frames):
        byte = leaf_data[mask_off + (k >> 3)]
        if (byte >> (7 - (k & 7))) & 1:
            yield k


class SlAnimDecoder:

    @staticmethod
    def decode(anim: SlAnim) -> Dict:
        """Decode a parsed animation into per-joint, per-frame keyframes.

        Returns a dict with the following keys (all values are dicts):
            constant_rotation: joint index -> (w, x, y, z)
            constant_position: joint index -> (x, y, z)
            constant_scale:    joint index -> (x, y, z)
            constant_attribute: attribute index -> float
            rotation:  joint index -> {frame: (w, x, y, z)}
            position:  joint index -> {frame: (x, y, z)}
            scale:     joint index -> {frame: (x, y, z)}
            attribute: attribute index -> {frame: float}
        """
        result = {
            "constant_rotation": {},
            "constant_position": {},
            "constant_scale": {},
            "constant_attribute": {},
            "rotation": {j: {} for j in anim.rotation_joints},
            "position": {j: {} for j in anim.position_joints},
            "scale": {j: {} for j in anim.scale_joints},
            "attribute": {a: {} for a in anim.attribute_indices},
        }

        # --- constant channels -------------------------------------------------
        # rotation: raw 6 byte smallest-3 quats
        for i, joint in enumerate(anim.constant_rotation_joints):
            result["constant_rotation"][joint] = decompress_smallest3(anim.rotation_anim, i * 6)

        # position / scale / attribute: bit-packed streams
        pos_offset = [0]
        for i, joint in enumerate(anim.constant_position_joints):
            result["constant_position"][joint] = _decode_vec3(
                anim.constant_position_frame_commands[i], anim.position_anim, pos_offset)

        scale_offset = [0]
        for i, joint in enumerate(anim.constant_scale_joints):
            result["constant_scale"][joint] = _decode_vec3(
                anim.constant_scale_frame_commands[i], anim.scale_anim, scale_offset)

        attr_offset = [0]
        for i, attr in enumerate(anim.constant_attribute_indices):
            result["constant_attribute"][attr] = decompress_value_bit_packed(
                anim.constant_attribute_frame_commands[i], anim.attribute_anim, attr_offset)

        # --- animated channels (blend branches) --------------------------------
        num_rot = len(anim.rotation_joints)
        num_pos = len(anim.position_joints)
        num_scale = len(anim.scale_joints)

        for branch in anim.blend_branches:
            leaf = branch.leaf
            frames = leaf.frames_num
            frame_off = leaf.frames_off
            mask_bytes = (frames + 7) >> 3

            # rotation: basis (6 bytes/joint) + frame data (6 bytes/key)
            rot_basis = leaf.offsets[0]
            rot_data = leaf.offsets[4]
            mask_off = leaf.offsets[8]
            for joint in anim.rotation_joints:
                result["rotation"][joint][frame_off] = decompress_smallest3(leaf.data, rot_basis)
                rot_basis += 6
                for k in _iter_mask_frames(leaf.data, mask_off, frames):
                    result["rotation"][joint][frame_off + k + 1] = decompress_smallest3(leaf.data, rot_data)
                    rot_data += 6
                mask_off += mask_bytes

            # position: basis (bit-packed) + frame data (bit-packed)
            pos_basis_data = leaf.data[leaf.offsets[1]:leaf.offsets[2]]
            pos_frame_data = leaf.data[leaf.offsets[5]:]
            basis_offset = [0]
            frame_offset = [0]
            mask_off = leaf.offsets[8] + num_rot * mask_bytes
            for i, joint in enumerate(anim.position_joints):
                header = anim.position_frame_commands[i]
                result["position"][joint][frame_off] = _decode_vec3(header, pos_basis_data, basis_offset)
                for k in _iter_mask_frames(leaf.data, mask_off, frames):
                    result["position"][joint][frame_off + k + 1] = _decode_vec3(header, pos_frame_data, frame_offset)
                mask_off += mask_bytes

            # scale: same as position
            scale_basis_data = leaf.data[leaf.offsets[2]:leaf.offsets[3]]
            scale_frame_data = leaf.data[leaf.offsets[6]:]
            basis_offset = [0]
            frame_offset = [0]
            mask_off = leaf.offsets[8] + (num_rot + num_pos) * mask_bytes
            for i, joint in enumerate(anim.scale_joints):
                header = anim.scale_frame_commands[i]
                result["scale"][joint][frame_off] = _decode_vec3(header, scale_basis_data, basis_offset)
                for k in _iter_mask_frames(leaf.data, mask_off, frames):
                    result["scale"][joint][frame_off + k + 1] = _decode_vec3(header, scale_frame_data, frame_offset)
                mask_off += mask_bytes

            # attribute: 1 component per value
            attr_basis_data = leaf.data[leaf.offsets[3]:leaf.offsets[4]]
            attr_frame_data = leaf.data[leaf.offsets[7]:]
            basis_offset = [0]
            frame_offset = [0]
            mask_off = leaf.offsets[8] + (num_rot + num_pos + num_scale) * mask_bytes
            for i, attr in enumerate(anim.attribute_indices):
                header = anim.attribute_frame_commands[i]
                result["attribute"][attr][frame_off] = decompress_value_bit_packed(header, attr_basis_data, basis_offset)
                for k in _iter_mask_frames(leaf.data, mask_off, frames):
                    result["attribute"][attr][frame_off + k + 1] = decompress_value_bit_packed(header, attr_frame_data, frame_offset)
                mask_off += mask_bytes

        return result
