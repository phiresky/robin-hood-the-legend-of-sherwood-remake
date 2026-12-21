"""Compare the native and reconstructed combat actions at half speed."""

from reel import SLOW_PAGES, prepare, present
from showfilm import encode

if __name__ == "__main__":
    prepare(SLOW_PAGES)
    encode("comparison", present(SLOW_PAGES, [112, 113], 2))
