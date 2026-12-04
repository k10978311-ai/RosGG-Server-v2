"""Login reply builders. The implementation lives in auth.loginapp."""

from . import loginapp

MODULE = "auth.loginapp"


def login_module():
    """Return the login implementation module."""
    return loginapp


decrypt_logon = loginapp.decrypt_logon
extract_blowfish_key = loginapp.extract_blowfish_key
extract_session_u32 = loginapp.extract_session_u32
custom_bf_encrypt = loginapp.custom_bf_encrypt
custom_bf_decrypt = loginapp.custom_bf_decrypt
build_reply = loginapp.build_reply
parse_mercury_probe = loginapp.parse_mercury_probe
extract_identify_version_point = loginapp.extract_identify_version_point
build_summarise_version_point = loginapp.build_summarise_version_point
build_probe_ack = loginapp.build_probe_ack
build_baseapp_reply = loginapp.build_baseapp_reply

__all__ = [
    "MODULE",
    "login_module",
    "decrypt_logon",
    "extract_blowfish_key",
    "extract_session_u32",
    "custom_bf_encrypt",
    "custom_bf_decrypt",
    "build_reply",
    "parse_mercury_probe",
    "extract_identify_version_point",
    "build_summarise_version_point",
    "build_probe_ack",
    "build_baseapp_reply",
]
