"""Status symbols that never fail to print."""

import click

_ASCII = str.maketrans({"✓": "+", "✗": "!", "●": "*", "·": "-", "…": "..."})


def symbols(text, stream=None):
    """Swap our symbols for ASCII when the output stream cannot encode them."""
    stream = stream or click.get_text_stream("stdout")
    try:
        text.encode(getattr(stream, "encoding", None) or "utf-8")
    except UnicodeEncodeError:
        return text.translate(_ASCII)
    return text
