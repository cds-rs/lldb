# lldb_rust/formatting.py
# Output formatting utilities

import struct


def hexdump(data, base):
    """Print a classic hexdump with address, hex bytes, and ASCII."""
    for off in range(0, len(data), 16):
        chunk = data[off : off + 16]
        hexs = ["%02x" % b for b in chunk]
        left = " ".join(hexs[:8]).ljust(23)
        right = " ".join(hexs[8:]).ljust(23)
        ascii_ = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
        print("%016x  %s  %s |%s|" % (base + off, left, right, ascii_))


def hexdump_words(data, base):
    """Print hexdump as u64 words (2 per line) with ASCII sidebar."""
    # Pad to multiple of 8
    padded = data + b'\x00' * ((8 - len(data) % 8) % 8)
    for off in range(0, len(padded), 16):
        chunk = padded[off : off + 16]
        words = struct.unpack('<QQ', chunk.ljust(16, b'\x00'))
        # Only show words that have real data
        actual_len = min(16, len(data) - off)
        if actual_len <= 0:
            break
        w0 = "0x%016x" % words[0] if actual_len > 0 else ""
        w1 = "0x%016x" % words[1] if actual_len > 8 else ""
        ascii_chunk = data[off : off + min(16, len(data) - off)]
        ascii_ = "".join(chr(b) if 32 <= b <= 126 else "." for b in ascii_chunk)
        print("%016x  %s  %s |%s|" % (base + off, w0, w1.ljust(18), ascii_))


def preview_utf8(b, max_len=200):
    """Decode bytes as UTF-8 with truncation."""
    s = b[:max_len].decode("utf-8", errors="replace")
    if len(b) > max_len:
        s += "..."
    return s


# Struct format characters for different sizes
_STRUCT_FORMATS = {
    (1, False): 'B',   # u8
    (2, False): 'H',   # u16
    (4, False): 'I',   # u32
    (8, False): 'Q',   # u64
    (1, True): 'b',    # i8
    (2, True): 'h',    # i16
    (4, True): 'i',    # i32
    (8, True): 'q',    # i64
    (4, 'f'): 'f',     # f32
    (8, 'f'): 'd',     # f64
}


def format_elements(data, base, element_size, display_format, max_elements=64):
    """
    Print data as typed elements.

    element_size: 1, 2, 4, or 8 bytes
    display_format: 'x' for hex, 'd' for decimal, 'f' for float
    """
    if element_size not in (1, 2, 4, 8):
        # Fall back to hexdump for unsupported sizes
        hexdump(data, base)
        return

    # Determine struct format
    is_float = display_format == 'f'
    is_signed = display_format == 'd'

    if is_float:
        fmt_char = _STRUCT_FORMATS.get((element_size, 'f'), 'I')
    else:
        fmt_char = _STRUCT_FORMATS.get((element_size, is_signed), 'I')

    num_elements = len(data) // element_size
    if num_elements > max_elements:
        num_elements = max_elements
        truncated = True
    else:
        truncated = False

    # Determine elements per line based on size
    if element_size == 1:
        per_line = 16
    elif element_size == 2:
        per_line = 8
    elif element_size == 4:
        per_line = 4
    else:  # 8 bytes
        per_line = 2

    # Format width for each element
    if display_format == 'x':
        width = element_size * 2 + 2  # 0x prefix + hex digits
        value_fmt = "0x%%0%dx" % (element_size * 2)
    elif display_format == 'f':
        width = 12
        value_fmt = "%12.6g"
    else:  # decimal
        width = 12
        value_fmt = "%12d"

    # Print elements
    for i in range(0, num_elements, per_line):
        addr = base + i * element_size
        line_elements = []
        for j in range(per_line):
            idx = i + j
            if idx >= num_elements:
                break
            offset = idx * element_size
            raw = data[offset:offset + element_size]
            if len(raw) < element_size:
                break
            value = struct.unpack('<' + fmt_char, raw)[0]
            line_elements.append(value_fmt % value)

        print("%016x  %s" % (addr, "  ".join(line_elements)))

    if truncated:
        print("  ... (truncated, showing first %d elements)" % max_elements)
