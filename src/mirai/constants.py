import os
import logging


PLUGIN_NAME = "MIrAI-LibreOffice"
_DEFAULT_USER_AGENT = PLUGIN_NAME
_current_user_agent = _DEFAULT_USER_AGENT


def build_user_agent(plugin_version="", lo_version=""):
    """Build a User-Agent string: MIrAI-LibreOffice/<plugin_ver> LibreOffice/<lo_ver>."""
    parts = [PLUGIN_NAME]
    if plugin_version:
        parts[0] = f"{PLUGIN_NAME}/{plugin_version}"
    if lo_version:
        parts.append(f"LibreOffice/{lo_version}")
    return " ".join(parts)


def set_user_agent(plugin_version="", lo_version=""):
    """Set the module-level User-Agent used by all HTTP helpers."""
    global _current_user_agent
    _current_user_agent = build_user_agent(plugin_version, lo_version)


def get_user_agent():
    """Return the current User-Agent string."""
    return _current_user_agent


# â”€â”€ UI colour palette (DSFR-inspired) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
_UI = {
    "bg":              0xFFFFFF,   # white background
    "bg_section":      0xF6F6F6,   # light-grey section background
    "bg_input":        0xFCFCFC,   # very light input background
    "bg_header":      0x000091,   # Bleu France (DSFR primary)
    "bg_accent":       0xF5F5FE,   # light blue accent
    "text":            0x161616,   # almost-black text
    "text_secondary":  0x666666,   # secondary grey text
    "text_light":      0x929292,   # light hint text
    "text_on_dark":    0xFFFFFF,   # white text on dark backgrounds
    "border":          0xDDDDDD,   # subtle border grey
    "primary":         0x000091,   # Bleu France
    "primary_hover":   0x1212FF,   # lighter blue
    "success":         0x18753C,   # DSFR success green
    "warning":         0xB34000,   # DSFR warning orange
    "error":           0xCE0500,   # DSFR error red
    "info":            0x0063CB,   # DSFR info blue
    "status_ok":       0x18753C,   # connected
    "status_warn":     0xB34000,   # anonymous ok
    "status_neutral":  0x929292,   # not tested
    "status_fail":     0xCE0500,   # not accessible
    "btn_primary_bg":  0x000091,   # primary button bg
    "btn_primary_fg":  0xFFFFFF,   # primary button text
    "btn_secondary_bg": 0xF6F6F6,  # secondary button bg
    "btn_secondary_fg": 0x161616,  # secondary button text
    "btn_danger_bg":   0xCE0500,   # danger button bg
    "btn_danger_fg":   0xFFFFFF,   # danger button text
    "separator":       0xE5E5E5,   # separator lines
    "font_title":      14,         # title font size
    "font_section":    11,         # section header font size
    "font_label":      10,         # label font size
    "font_body":       9,          # body text font size
    "font_small":      8,          # small caption font size
}


# Configure logging once at module level (thread-safe, not per-call)
_log_file_path = os.path.join(os.path.expanduser('~'), 'log.txt')
logging.basicConfig(filename=_log_file_path, level=logging.INFO, format='%(asctime)s - %(message)s')


def _with_user_agent(headers=None):
    result = dict(headers) if headers else {}
    if "User-Agent" not in result:
        result["User-Agent"] = get_user_agent()
    return result


def _redact_header_value(name, value):
    key = str(name or "").strip().lower()
    if key in ("authorization", "x-api-key", "api-key", "proxy-authorization", "x-relay-key"):
        return "<redacted>"
    return value


def _redacted_headers(headers):
    safe = {}
    for key, value in (headers or {}).items():
        safe[key] = _redact_header_value(key, value)
    return safe


def _curl_headers_for_log(headers):
    parts = []
    for key, value in (headers or {}).items():
        safe_value = _redact_header_value(key, value)
        parts.append(f"-H '{key}: {safe_value}'")
    return " ".join(parts)


def log_to_file(message):
    logging.info(message)
