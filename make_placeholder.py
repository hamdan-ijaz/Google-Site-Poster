import struct
import zlib

def write_png(path, width, height, rgb):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    row = bytes([0]) + bytes(rgb) * width
    raw = row * height
    idat = zlib.compress(raw, 9)
    png = sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)

write_png(r"E:\google-sites-tool\output\placeholder_banner.png", 1280, 720, (30, 90, 150))
write_png(r"E:\google-sites-tool\output\placeholder_1.png", 800, 800, (200, 80, 60))
write_png(r"E:\google-sites-tool\output\placeholder_2.png", 800, 800, (80, 160, 90))
write_png(r"E:\google-sites-tool\output\placeholder_3.png", 800, 800, (180, 150, 40))
print("done")
