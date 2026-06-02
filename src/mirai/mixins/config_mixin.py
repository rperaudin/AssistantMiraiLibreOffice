import json
import os
import time
import uno

from ..constants import log_to_file

_MIRAI_DIR = os.path.dirname(os.path.dirname(__file__))

class ConfigMixin:
    def _log(self, message):
        log_to_file(message)

    # Condensed action names for telemetry â€” appears as plugin.action attribute
    def _get_user_config_dir(self):
        path_settings = self.sm.createInstanceWithContext('com.sun.star.util.PathSettings', self.ctx)
        user_config_path = getattr(path_settings, "UserConfig")
        if user_config_path.startswith('file://'):
            user_config_path = str(uno.fileUrlToSystemPath(user_config_path))
        return user_config_path
    def _get_telemetry_defaults(self):
        """Return default values for telemetry configuration."""
        return {
            "telemetryEnabled": True,
            "telemetryEndpoint": "https://traces.cpin.numerique-interieur.com/v1/traces",
            "telemetrySel": "mirai_salt",
            "telemetryAuthorizationType": "Basic",
            "telemetryKey": self._decode_default_key(),
            "telemetryHost": "",
            "telemetrylogJson": False,
            "telemetryFormatProtobuf": False
        }

    def _get_config_from_file(self, key, default, telemetry_defaults=None):
        name_file = "config.json"
        package_file = "config.default.json"
        path_settings = self.sm.createInstanceWithContext('com.sun.star.util.PathSettings', self.ctx)

        user_config_path = getattr(path_settings, "UserConfig")

        if user_config_path.startswith('file://'):
            user_config_path = str(uno.fileUrlToSystemPath(user_config_path))

        # Ensure the path ends with the filename
        config_file_path = os.path.join(user_config_path, name_file)

        user_config_data = None
        package_config_data = None

        # Load user config (if present)
        if os.path.exists(config_file_path):
            try:
                with open(config_file_path, 'r', encoding='utf-8') as file:
                    user_config_data = json.load(file)
            except (IOError, json.JSONDecodeError):
                user_config_data = None
        else:
            log_to_file(f"Config file not found in user profile: {config_file_path}")

        # Load packaged config.default.json (inside extension)
        package_config_candidates = [
            os.path.join(_MIRAI_DIR, package_file),
            os.path.abspath(os.path.join(_MIRAI_DIR, '..', '..', package_file)),
        ]
        for package_config_path in package_config_candidates:
            if os.path.exists(package_config_path):
                try:
                    with open(package_config_path, 'r', encoding='utf-8') as file:
                        package_config_data = json.load(file)
                    break
                except (IOError, json.JSONDecodeError):
                    package_config_data = None

        # If user config missing or invalid, initialize from package defaults
        if not isinstance(user_config_data, dict) or not user_config_data:
            if isinstance(package_config_data, dict) and package_config_data:
                try:
                    with open(config_file_path, 'w', encoding='utf-8') as file:
                        json.dump(package_config_data, file, indent=4, ensure_ascii=False)
                    user_config_data = dict(package_config_data)
                    log_to_file(f"Config initialized from package defaults: {config_file_path}")
                except Exception:
                    user_config_data = None

        # Merge: packaged defaults overridden by user config
        config_data = {}
        if isinstance(package_config_data, dict):
            config_data.update(package_config_data)
        if isinstance(user_config_data, dict):
            config_data.update(user_config_data)

        # Debug: log where token is read from (masked)
        if key == "llm_api_tokens":
            try:
                raw_value = config_data.get(key, default)
                masked = ""
                if raw_value:
                    text = str(raw_value)
                    masked = text[:2] + "***" + text[-2:] if len(text) > 4 else "*" * len(text)
                log_to_file(
                    "Config read llm_api_tokens "
                    f"path={config_file_path} "
                    f"user_present={bool(user_config_data)} "
                    f"package_present={bool(package_config_data)} "
                    f"value={masked}"
                )
            except Exception:
                pass

        # Upgrade user config if package has higher configVersion
        pkg_version = None
        user_version = None
        try:
            pkg_version = int(config_data.get("configVersion")) if "configVersion" in config_data else None
        except Exception:
            pkg_version = None
        try:
            user_version = int(user_config_data.get("configVersion")) if isinstance(user_config_data, dict) and "configVersion" in user_config_data else None
        except Exception:
            user_version = None
        if pkg_version is not None and (user_version is None or user_version < pkg_version):
            try:
                merged = {}
                if isinstance(package_config_data, dict):
                    merged.update(package_config_data)
                if isinstance(user_config_data, dict):
                    merged.update(user_config_data)
                merged["configVersion"] = pkg_version
                with open(config_file_path, 'w') as file:
                    json.dump(merged, file, indent=4)
                config_data = merged
                log_to_file(f"Config upgraded to version {pkg_version}: {config_file_path}")
            except Exception:
                pass

        if not config_data:
            return default

        # Get the value from config file
        value = config_data.get(key, default)

        # If telemetry key is empty string and we have a default from telemetry_defaults, use it
        if telemetry_defaults and key == "telemetryKey" and (value == "" or value is None) and key in telemetry_defaults:
            return telemetry_defaults[key]

        return value
    def _select_settings(self, config_data):
        if not isinstance(config_data, dict):
            return None
        for candidate in ("config", "settings", "parameters", "mirai", "mirai_config", "miraiConfig"):
            value = config_data.get(candidate)
            if isinstance(value, dict):
                return value
        return None
    def _persist_bootstrap_config(self, config_data):
        """Write key bootstrap values (LLM, telemetry) into local config file."""
        try:
            inner = config_data.get("config", {}) if isinstance(config_data, dict) else {}
            if not isinstance(inner, dict):
                return
            keys_to_sync = [
                "llm_base_urls", "llm_api_tokens",
                "llm_default_models", "systemPrompt",
                "telemetryEndpoint", "telemetryKey",
                "telemetryAuthorizationType", "telemetrySel",
                "relayAssistantBaseUrl",
                "doc_url", "portal_url",
                "keycloak_redirect_uri", "keycloak_allowed_redirect_uri",
                "analyze_range_max_tokens", "llm_request_timeout_seconds",
                "simplify_selection_max_tokens", "simplify_selection_system_prompt",
                "extend_selection_max_tokens", "extend_selection_system_prompt",
                "edit_selection_max_new_tokens", "edit_selection_system_prompt",
                "summarize_selection_max_tokens", "summarize_selection_system_prompt",
            ]
            # Keys that are only written locally if the user has no local value yet
            user_preference_keys = {"llm_default_models"}
            for key in keys_to_sync:
                if key in inner:
                    val = inner[key]
                    current = self._get_config_from_file(key, None)
                    if key in user_preference_keys:
                        # Only set from DM if user has no local preference
                        if not current and val:
                            self.set_config(key, val)
                    elif val != current and val != "":
                        self.set_config(key, val)
                        if key == "llm_api_tokens":
                            log_to_file(f"[persist] llm_api_tokens synced from DM ({len(str(val))} chars)")
            log_to_file("Bootstrap config persisted to local file")
        except Exception as e:
            log_to_file(f"Failed to persist bootstrap config: {str(e)}")
    def _get_setting(self, key):
        now = time.time()
        cache_fresh = bool(self.config_cache and (now - self.config_loaded_at) < self.config_ttl)
        if not cache_fresh:
            self._schedule_config_refresh(force=not bool(self.config_cache), reason=f"get_setting:{key}")
        config_data = self.config_cache if isinstance(self.config_cache, dict) else None
        if not config_data:
            return None
        settings = self._select_settings(config_data)
        if isinstance(settings, dict) and key in settings:
            return settings.get(key)
        return None

    def get_config(self, key, default):
        # Check for telemetry defaults first
        telemetry_defaults = self._get_telemetry_defaults()
        if key in telemetry_defaults and default is None:
            default = telemetry_defaults[key]

        if key == "llm_base_urls":
            config_value = self._get_setting("llm_base_urls")
            if config_value is not None:
                if len(str(config_value)) >= 6:
                    return config_value
            return self._get_config_from_file("llm_base_urls", default, telemetry_defaults=telemetry_defaults)

        if key == "llm_api_tokens":
            config_value = self._get_setting("llm_api_tokens")
            if config_value is not None:
                if len(str(config_value)) >= 6:
                    return config_value
            return self._get_config_from_file("llm_api_tokens", default, telemetry_defaults=telemetry_defaults)

        if key == "llm_default_models":
            local_model = str(self._get_config_from_file("llm_default_models", "", telemetry_defaults=telemetry_defaults)).strip()
            config_model = self._get_setting("llm_default_models")
            config_model = str(config_model).strip() if config_model is not None else ""
            if config_model and len(config_model) < 6:
                config_model = ""

            endpoint = self.get_config("llm_base_urls", "http://127.0.0.1:5000")
            api_key = self.get_config("llm_api_tokens", "")
            is_openwebui = True
            if not is_openwebui:
                endpoint_lower = str(endpoint).lower()
                if "/api" in endpoint_lower and "/v1" not in endpoint_lower:
                    is_openwebui = True

            models = self._get_cached_models(str(endpoint), str(api_key), is_openwebui)

            if local_model:
                if not models or local_model in models:
                    log_to_file(f"Model selection (local): {local_model}")
                    return local_model
                log_to_file(f"Model not found in list (local): {local_model}")

            if config_model:
                if not models or config_model in models:
                    log_to_file(f"Model selection (dm): {config_model}")
                    return config_model
                log_to_file(f"Model not found in list (dm): {config_model}")

            if models:
                log_to_file(f"Model selection (fallback first): {models[0]}")
                return models[0]

            fallback = local_model or config_model or default
            if fallback:
                log_to_file(f"Model selection (fallback): {fallback}")
            return fallback

        config_value = self._get_setting(key)
        if config_value is not None:
            return config_value

        return self._get_config_from_file(key, default, telemetry_defaults=telemetry_defaults)

    def set_config(self, key, value):
        name_file = "config.json"

        path_settings = self.sm.createInstanceWithContext('com.sun.star.util.PathSettings', self.ctx)
        user_config_path = getattr(path_settings, "UserConfig")

        if user_config_path.startswith('file://'):
            user_config_path = str(uno.fileUrlToSystemPath(user_config_path))

        config_file_path = os.path.join(user_config_path, name_file)

        with self._config_write_lock:
            if os.path.exists(config_file_path):
                try:
                    with open(config_file_path, 'r', encoding='utf-8') as file:
                        config_data = json.load(file)
                except (IOError, json.JSONDecodeError):
                    config_data = {}
            else:
                config_data = {}

            config_data[key] = value
            if key == "llm_default_models":
                log_to_file(f"Model saved (local): {value}")

            try:
                with open(config_file_path, 'w', encoding='utf-8') as file:
                    json.dump(config_data, file, indent=4, ensure_ascii=False)
            except IOError as e:
                log_to_file(f"Error writing to {config_file_path}: {e}")

    def _as_bool(self, value):
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        if isinstance(value, (int, float)):
            return value != 0
        return False
