"""Text for reports. A Word file cannot hold control characters, for example from a pasted table."""


def printable(value) -> str:
    """Text with control characters replaced by spaces. Line breaks and tabs stay."""
    return "".join(c if c.isprintable() or c in "\n\r\t" else " " for c in str(value))
