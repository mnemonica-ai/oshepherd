"""Text that never fails to print, whatever the terminal's encoding."""

import click

_ASCII = str.maketrans({"✓": "+", "✗": "!", "●": "*", "·": "-", "…": "..."})


def symbols(text, stream=None):
    """Swap our symbols for ASCII, and other text the stream can't encode for "?"."""
    stream = stream or click.get_text_stream("stdout")
    encoding = getattr(stream, "encoding", None) or "utf-8"
    try:
        text.encode(encoding)
    except UnicodeEncodeError:
        return text.translate(_ASCII).encode(encoding, "replace").decode(encoding)
    return text
