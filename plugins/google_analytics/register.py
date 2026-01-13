from typing import Optional, Dict


def register(globals_dict: Optional[Dict] = None):
    """Register the GoogleAnalyticsPlugin class into a PLUGINS list on the
    provided globals_dict. If globals_dict is None, return the plugin class.

    The function is idempotent: calling repeatedly will not add duplicates.
    """
    # Local import to avoid heavy imports at module import time
    try:
        from .plugin import GoogleAnalyticsPlugin
    except Exception as e:
        print(f"Could not import GoogleAnalyticsPlugin for registration: {e}")
        if globals_dict is None:
            return None
        return
    if globals_dict is None:
        return GoogleAnalyticsPlugin
    existing = globals_dict.get("PLUGINS")
    if existing is None:
        globals_dict["PLUGINS"] = [GoogleAnalyticsPlugin]
        print("Registered GoogleAnalyticsPlugin (created PLUGINS)")
        return
    # Ensure idempotency: don't add if same class object already present
    if any(p is GoogleAnalyticsPlugin for p in existing):
        print("GoogleAnalyticsPlugin already registered")
        return
    existing.append(GoogleAnalyticsPlugin)
    print("Appended GoogleAnalyticsPlugin to existing PLUGINS list")
