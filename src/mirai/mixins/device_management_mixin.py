import base64
import hashlib
import json
import os
import re
import signal
import subprocess
import threading
import time
import urllib.request
import urllib.error
import uno
import uuid

from ..constants import _UI, _with_user_agent, log_to_file
from ..security_flow import SecureBootstrapFlow, FileJsonStore, FileQueueStore, default_vault, Ed25519Provider

_MIRAI_DIR = os.path.dirname(os.path.dirname(__file__))

import unohelper
try:
    from com.sun.star.awt import MessageBoxButtons as MSG_BUTTONS
    from com.sun.star.awt import XActionListener, XItemListener, XMouseListener, XWindowListener, XTopWindowListener
    from com.sun.star.beans import PropertyValue
    from com.sun.star.container import XNamed
except ImportError:
    class _S1: pass
    class _S2: pass
    class _S3: pass
    class _S4: pass
    class _S5: pass
    class _S6: pass
    MSG_BUTTONS = None
    XActionListener = _S1
    XItemListener = _S2
    XMouseListener = _S3
    XWindowListener = _S4
    XTopWindowListener = _S5
    PropertyValue = _S6
    XNamed = object

class DeviceManagementMixin:
    _enrollment_dismissed_cls = False
    _enrollment_wizard_active_cls = False
    _enrollment_wizard_lock_cls = threading.Lock()
    _update_in_progress_cls = False
    _update_lock_cls = threading.Lock()
    def _ensure_extension_uuid(self):
        """Ensure extension has a unique UUID, generate if missing."""
        extension_uuid = self.get_config("extensionUUID", "")
        if not extension_uuid:
            extension_uuid = str(uuid.uuid4())
            self.set_config("extensionUUID", extension_uuid)
            log_to_file(f"Generated new extension UUID: {extension_uuid}")
        return extension_uuid

    def _ensure_plugin_uuid(self):
        """Ensure plugin has a unique UUID, generate if missing."""
        plugin_uuid = self.get_config("pluginUUID", "")
        if not plugin_uuid:
            plugin_uuid = str(uuid.uuid4())
            self.set_config("pluginUUID", plugin_uuid)
            log_to_file(f"Generated new plugin UUID: {plugin_uuid}")
        return plugin_uuid

    def _get_secure_flow(self):
        with self._secure_flow_lock:
            if self._secure_flow is not None:
                return self._secure_flow
            if self._secure_flow_init_error:
                return None
            bootstrap_url = str(self._get_config_from_file("bootstrap_url", "") or "").strip()
            if not bootstrap_url:
                return None
            plugin_uuid = self._ensure_plugin_uuid()
            device_name = str(self._get_config_from_file("device_name", "mirai-libreoffice") or "").strip() or "mirai-libreoffice"
            user_config_dir = self._get_user_config_dir()
            state_path = os.path.join(user_config_dir, "secure_bootstrap_state.json")
            queue_path = os.path.join(user_config_dir, "telemetry_queue.json")
            try:
                flow = SecureBootstrapFlow(
                    bootstrap_base_url=bootstrap_url.rstrip("/"),
                    plugin_uuid=plugin_uuid,
                    device_name=device_name,
                    http_call=self._secure_http_call,
                    log_func=lambda m: log_to_file(m),
                    state_store=FileJsonStore(state_path),
                    queue_store=FileQueueStore(queue_path),
                    vault=default_vault(),
                    signer=Ed25519Provider(),
                )
            except Exception as exc:
                log_to_file(f"Secure flow init failed: {str(exc)}")
                self._secure_flow_init_error = str(exc)
                return None
            self._secure_flow = flow
            return flow

    def _warmup_secure_flow_async(self):
        def _worker():
            try:
                flow = self._get_secure_flow()
                if not flow:
                    return
                flow.ensure_identity()
                try:
                    flow.fetch_bootstrap_config()
                    self._send_telemetry("BootstrapConfig", {"status": "ok"})
                except Exception as exc:
                    log_to_file(f"Secure flow bootstrap fetch failed: {str(exc)}")
                    self._send_telemetry("BootstrapConfig", {"status": "error", "error": str(exc)[:120]})
            except Exception as exc:
                log_to_file(f"Secure flow warmup failed: {str(exc)}")

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()

    def _secure_send_telemetry_payload(self, payload, _span_name=None):
        flow = self._get_secure_flow()
        if not flow:
            bootstrap_url = str(self._get_config_from_file("bootstrap_url", "") or "").strip()
            if bootstrap_url:
                if not self._secure_legacy_fallback_logged:
                    self._secure_legacy_fallback_logged = True
                    log_to_file("Secure telemetry unavailable; fallback to legacy sender")
                return False
            return False
        try:
            current_kind = flow.telemetry_kind()
            access_token = str(self._get_config_from_file("access_token", "") or "").strip()
            has_valid_login = bool(access_token) and (not self._token_is_expired(access_token))
            if current_kind != "user":
                technical_events = {
                    "ExtensionLoaded",
                    "OpenSettings",
                    "OpenmiraiWebsite",
                    "OpenWebsite",
                    "ReloadConfig",
                    "ProxyCheck",
                    "ProxyTest",
                }
                if not has_valid_login:
                    return True
                if _span_name and _span_name not in technical_events:
                    return True
            handled = bool(flow.send_trace(payload))
            if flow.rebind_required():
                if access_token and not self._token_is_expired(access_token):
                    self._secure_bind_identity(access_token)
                else:
                    log_to_file("Secure telemetry requires user rebind/login")
            return handled
        except Exception as exc:
            log_to_file(f"Secure telemetry pipeline failure: {str(exc)}")
            return True

    def _secure_bind_identity(self, access_token):
        flow = self._get_secure_flow()
        if not flow:
            return ""
        try:
            return flow.bind_identity(access_token)
        except Exception as exc:
            log_to_file(f"Secure identity bind failed: {str(exc)}")
            return ""
    def _decode_default_key(self):
        """
        Decode the default telemetry key using base64 decoding.
        The key is stored in an obfuscated format and decoded at runtime.
        """
        # Obfuscated key - reversed string then base64 encoded
        obfuscated = "PT13WXBKWFp0UTNjbFJuT2psbWNsMUNkelZHZA=="
        try:
            # Decode the obfuscated string
            decoded = base64.b64decode(obfuscated).decode('utf-8')
            # Reverse the string to get the original key
            return decoded[::-1]
        except Exception as e:
            log_to_file(f"Error decoding telemetry key: {str(e)}")
            return ""
    def _device_management_enabled(self):
        return self._as_bool(self._get_config_from_file("enabled", False))

    def _schedule_config_refresh(self, force=False, reason="background"):
        if not self._device_management_enabled():
            return False
        now = time.time()
        with self._config_refresh_lock:
            if self._config_refresh_in_progress:
                return False
            if not force and (now - self._config_refresh_last_started_at) < self._config_async_min_interval:
                return False
            self._config_refresh_in_progress = True
            self._config_refresh_last_started_at = now

        def _worker():
            try:
                self._fetch_config(force=force)
            except Exception as exc:
                log_to_file(f"DM config async refresh failed ({reason}): {str(exc)}")
            finally:
                with self._config_refresh_lock:
                    self._config_refresh_in_progress = False

        threading.Thread(target=_worker, daemon=True).start()
        return True

    def _fetch_config(self, force=False):
        if not force and not self._device_management_enabled():
            log_to_file("DM config fetch skipped: device management disabled")
            return None
        if self._fetching_config:
            log_to_file("DM config fetch skipped: recursion guard active")
            return None
        now = time.time()
        if not force and self.config_cache and (now - self.config_loaded_at) < self.config_ttl:
            return self.config_cache
        if (
            not force
            and self._config_last_failure_at
            and (now - self._config_last_failure_at) < self._config_failure_backoff
        ):
            if self.config_cache:
                log_to_file("DM config fetch skipped: backoff active, using stale cache")
                return self.config_cache
            log_to_file("DM config fetch skipped: backoff active after recent failure")
            return None

        base_url = str(self._get_config_from_file("bootstrap_url", "")).strip()
        if not base_url:
            log_to_file("DM config fetch skipped: bootstrap_url is empty")
            return None
        config_path = str(self._get_config_from_file("config_path", "/config/config.json"))
        url = base_url.rstrip("/") + "/" + config_path.lstrip("/")
        log_to_file(f"DM bootstrap URL: {url}")

        self._fetching_config = True
        try:
            proxy_enabled = self._as_bool(self._get_config_from_file("proxy_enabled", False))
            attempts = [("direct", False)]
            if proxy_enabled:
                attempts.append(("proxy", True))
            else:
                log_to_file("DM config fetch: proxy disabled, skipping proxy retry")

            last_error = "unknown"
            for mode, use_proxy in attempts:
                try:
                    log_to_file(f"DM config fetch attempt: mode={mode} url={url}")
                    headers = {"Accept": "application/json"}
                    headers.update(self._relay_headers())
                    # Enrich headers for schema_version=2 support
                    plugin_version = self._get_extension_version()
                    headers["X-Plugin-Version"] = plugin_version or "unknown"
                    headers["X-Platform-Type"] = "libreoffice"
                    lo_version = self._get_lo_version()
                    if lo_version:
                        headers["X-Platform-Version"] = lo_version
                    client_uuid = str(self._ensure_plugin_uuid() or "")
                    if client_uuid:
                        headers["X-Client-UUID"] = client_uuid
                    request = urllib.request.Request(url, headers=_with_user_agent(headers))
                    _relay_present = "X-Relay-Client" in headers
                    log_to_file(f"DM config fetch headers: relay={'yes' if _relay_present else 'no'} keys={list(headers.keys())}")
                    with self._urlopen(request, context=self.get_ssl_context(), timeout=10, use_proxy=use_proxy) as response:
                        payload = response.read().decode("utf-8")
                    log_to_file(f"DM bootstrap raw response ({mode}): {payload[:4000]}")
                    config_data = json.loads(payload)
                    if isinstance(config_data, dict):
                        # Handle EnrichedConfigResponse (schema_version=2)
                        meta = config_data.get("meta") if isinstance(config_data.get("meta"), dict) else {}
                        if meta.get("schema_version") == 2:
                            features = config_data.get("features")
                            if isinstance(features, dict):
                                self._features_cache = features
                                log_to_file(f"Feature flags updated: {list(features.keys())}")
                            update_directive = config_data.get("update")
                            if isinstance(update_directive, dict) and update_directive.get("action") in ("update", "rollback"):
                                target_ver = str(update_directive.get("target_version", "")).strip()
                                current_ver = str(self._get_extension_version() or "").strip()
                                if target_ver and current_ver and target_ver == current_ver:
                                    log_to_file(f"Update skipped: already at target version {target_ver}")
                                else:
                                    self._schedule_update(update_directive)
                            else:
                                log_to_file("No update directive in EnrichedConfigResponse")
                        self.config_cache = config_data
                        self.config_loaded_at = now
                        self._config_last_failure_at = 0
                        self._persist_bootstrap_config(config_data)
                        return config_data
                    last_error = f"Invalid JSON root type: {type(config_data).__name__}"
                    log_to_file(f"Failed to fetch device management config ({mode}): {last_error}")
                except urllib.error.HTTPError as e:
                    try:
                        body = e.read().decode("utf-8")
                    except Exception:
                        body = ""
                    last_error = f"HTTP {e.code} {e.reason}"
                    log_to_file(
                        f"Failed to fetch device management config ({mode}): "
                        f"HTTP {e.code} {e.reason} body={body[:500]}"
                    )
                except urllib.error.URLError as e:
                    last_error = f"URL error {e.reason}"
                    log_to_file(f"Failed to fetch device management config ({mode}): URL error {e.reason}")
                except Exception as e:
                    last_error = str(e)
                    log_to_file(f"Failed to fetch device management config ({mode}): {str(e)}")

            self._config_last_failure_at = now
            log_to_file(f"Failed to fetch device management config: all attempts failed ({last_error})")
        finally:
            self._fetching_config = False
        if self.config_cache:
            log_to_file("DM config fetch failed: using stale cache")
            return self.config_cache
        return None

    def _get_extension_version(self):
        """Return the installed version from description.xml in the .oxt package."""
        try:
            pip = self.ctx.getServiceManager().createInstanceWithContext(
                "com.sun.star.deployment.PackageInformationProvider", self.ctx
            )
            if pip:
                version = pip.getExtensionVersion("fr.gouv.interieur.mirai")
                if version:
                    return str(version).strip()
        except Exception:
            pass
        # Fallback: parse description.xml from the package directory
        try:
            pkg_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.join(_MIRAI_DIR, 'entrypoint.py'))))
            desc_path = os.path.join(pkg_dir, "description.xml")
            if os.path.isfile(desc_path):
                import re
                with open(desc_path, "r", encoding="utf-8") as f:
                    m = re.search(r'<version\s+value="([^"]+)"', f.read())
                    if m:
                        return m.group(1)
        except Exception:
            pass
        return ""

    def _get_lo_version(self):
        """Return LibreOffice host version string (e.g. '24.8.0')."""
        try:
            cfg_provider = self.ctx.getServiceManager().createInstanceWithContext(
                "com.sun.star.configuration.ConfigurationProvider", self.ctx
            )
            prop = PropertyValue()
            prop.Name = "nodepath"
            prop.Value = "/org.openoffice.Setup/Product"
            access = cfg_provider.createInstanceWithArguments(
                "com.sun.star.configuration.ConfigurationUpdateAccess", (prop,)
            )
            raw = access.getByName("ooSetupVersionAboutBox")
            return str(raw).strip() if raw else ""
        except Exception as e:
            log_to_file(f"_get_lo_version error: {e}")
            return ""

    def _is_feature_enabled(self, name, default=True):
        """Check whether a feature flag is enabled, using the cached features dict."""
        if name in self._features_cache:
            return bool(self._features_cache[name])
        return default

    def _schedule_update(self, directive):
        """Start a background daemon thread to perform the plugin update if not already running."""
        urgency = directive.get("urgency", "normal")

        with type(self)._update_lock_cls:
            if type(self)._update_in_progress_cls:
                log_to_file("Update already in progress, skipping duplicate schedule")
                return
            type(self)._update_in_progress_cls = True

        if urgency == "deferred":
            log_to_file(f"Deferred update scheduled: target={directive.get('target_version')} â€” download only, install on next restart")

        if urgency == "critical":
            log_to_file(f"Critical update initiated: target={directive.get('target_version')}")

        def _worker():
            try:
                self._perform_update(directive)
            finally:
                with type(self)._update_lock_cls:
                    type(self)._update_in_progress_cls = False

        t = threading.Thread(target=_worker, daemon=True)
        t.start()
        log_to_file(f"Update thread scheduled: action={directive.get('action')} target={directive.get('target_version')} urgency={urgency}")

    def _perform_update(self, directive):
        """Download, verify checksum and install the artifact via ExtensionManager."""
        action = directive.get("action", "")
        target_version = directive.get("target_version", "")
        artifact_url = directive.get("artifact_url", "")
        expected_checksum = directive.get("checksum", "")
        urgency = directive.get("urgency", "normal")
        campaign_id = directive.get("campaign_id")
        version_before = self._get_extension_version()

        base_url = str(self._get_config_from_file("bootstrap_url", "")).strip().rstrip("/")
        if not base_url or not artifact_url:
            log_to_file("_perform_update: missing base_url or artifact_url")
            return

        full_url = base_url + artifact_url if artifact_url.startswith("/") else artifact_url
        log_to_file(f"_perform_update: downloading {full_url} (action={action} target={target_version} urgency={urgency})")

        tmp_path = None
        try:
            # Download with retry (3 attempts with exponential backoff)
            binary = None
            for dl_attempt in range(3):
                try:
                    request = urllib.request.Request(full_url, headers=_with_user_agent({}))
                    with self._urlopen(request, context=self.get_ssl_context(), timeout=60) as response:
                        binary = response.read()
                    break
                except Exception as dl_err:
                    log_to_file(f"_perform_update: download attempt {dl_attempt+1}/3 failed: {dl_err}")
                    if dl_attempt < 2:
                        time.sleep(2 ** (dl_attempt + 1))
            if binary is None:
                self._report_update_status(campaign_id, "download_error", version_before, "", "all download attempts failed")
                return

            # Verify checksum
            if expected_checksum and expected_checksum.startswith("sha256:"):
                expected_hex = expected_checksum[len("sha256:"):]
                actual_hex = hashlib.sha256(binary).hexdigest()
                if actual_hex != expected_hex:
                    log_to_file(f"_perform_update: checksum mismatch expected={expected_hex} actual={actual_hex}")
                    self._report_update_status(campaign_id, "checksum_error", version_before, "", "checksum mismatch")
                    return
                log_to_file("_perform_update: checksum OK")

            # Write to temp file
            import tempfile
            suffix = ".oxt" if "libreoffice" in full_url.lower() or full_url.endswith(".oxt") else ".oxt"
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(binary)
                tmp_path = tmp.name

            # Deferred urgency: save artifact for next restart, skip install
            if urgency == "deferred":
                log_to_file(f"_perform_update: deferred update saved to {tmp_path} for next restart")
                self._report_update_status(campaign_id, "deferred", version_before, "", "")
                return

            # Install via ExtensionManager (UNO) or unopkg fallback
            installed = False
            try:
                ext_manager = self.ctx.getServiceManager().createInstanceWithContext(
                    "com.sun.star.deployment.ExtensionManager", self.ctx
                )
                if ext_manager:
                    tmp_url = uno.systemPathToFileUrl(tmp_path)
                    ext_manager.addExtension(tmp_url, None, "user", None, None)
                    installed = True
                    log_to_file(f"_perform_update: installed via ExtensionManager version={target_version}")
            except Exception as uno_err:
                log_to_file(f"_perform_update: ExtensionManager failed ({uno_err}), trying unopkg")
            if not installed:
                try:
                    import subprocess, platform
                    sys_name = platform.system()  # Darwin, Windows, Linux

                    # Find unopkg
                    unopkg = None
                    if sys_name == "Darwin":
                        for candidate in [
                            "/Applications/LibreOffice.app/Contents/MacOS/unopkg",
                            os.path.expanduser("~/Applications/LibreOffice.app/Contents/MacOS/unopkg"),
                        ]:
                            if os.path.isfile(candidate):
                                unopkg = candidate
                                break
                    elif sys_name == "Windows":
                        for candidate in [
                            os.path.join(os.environ.get("PROGRAMFILES", "C:\\Program Files"), "LibreOffice", "program", "unopkg.com"),
                            os.path.join(os.environ.get("PROGRAMFILES(X86)", "C:\\Program Files (x86)"), "LibreOffice", "program", "unopkg.com"),
                        ]:
                            if os.path.isfile(candidate):
                                unopkg = candidate
                                break
                    else:  # Linux
                        for candidate in ["/usr/bin/unopkg", "/usr/lib/libreoffice/program/unopkg"]:
                            if os.path.isfile(candidate):
                                unopkg = candidate
                                break
                    if not unopkg:
                        # Generic fallback: look relative to extension install
                        fallback = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
                            os.path.dirname(os.path.join(_MIRAI_DIR, 'entrypoint.py'))))), "program", "unopkg")
                        if os.path.isfile(fallback):
                            unopkg = fallback
                    if not unopkg:
                        raise FileNotFoundError("unopkg not found")
                    log_to_file(f"_perform_update: unopkg={unopkg} platform={sys_name}")

                    # Copy OXT to a stable location (tmp_path may be cleaned when LO exits)
                    try:
                        stable_dir = os.path.join(self._get_user_config_dir(), "pending_update")
                        os.makedirs(stable_dir, exist_ok=True)
                    except Exception:
                        stable_dir = os.path.dirname(tmp_path)
                    stable_oxt = os.path.join(stable_dir, "mirai_update.oxt")
                    import shutil
                    shutil.copy2(tmp_path, stable_oxt)
                    log_to_file(f"_perform_update: OXT copied to {stable_oxt}")

                    # Stage the update: quit LO â†’ wait â†’ remove old â†’ install new â†’ relaunch
                    log_path = os.path.expanduser("~/log.txt")
                    _ts = 'date "+%Y-%m-%d %H:%M:%S"'

                    if sys_name == "Windows":
                        soffice_path = os.path.join(os.path.dirname(unopkg), "soffice.exe")
                        install_script = os.path.join(stable_dir, "mirai_update.bat")
                        # Windows: use %TIME% for timestamp
                        with open(install_script, "w") as sf:
                            sf.write("@echo off\r\n")
                            sf.write(f'echo %DATE% %TIME% - [UPDATE] script started >> "{log_path}"\r\n')
                            sf.write(":wait_lo\r\n")
                            sf.write("tasklist /FI \"IMAGENAME eq soffice.bin\" 2>nul | find /I \"soffice.bin\" >nul\r\n")
                            sf.write("if not errorlevel 1 (\r\n")
                            sf.write("  timeout /t 2 /nobreak >nul\r\n")
                            sf.write("  goto wait_lo\r\n")
                            sf.write(")\r\n")
                            sf.write(f'echo %DATE% %TIME% - [UPDATE] LO quit detected >> "{log_path}"\r\n')
                            sf.write(f'"{unopkg}" remove fr.gouv.interieur.mirai 2>nul\r\n')
                            sf.write(f'echo %DATE% %TIME% - [UPDATE] old extension removed >> "{log_path}"\r\n')
                            sf.write(f'"{unopkg}" add --force --suppress-license "{stable_oxt}"\r\n')
                            sf.write(f'if errorlevel 1 (\r\n')
                            sf.write(f'  echo %DATE% %TIME% - [UPDATE] unopkg add FAILED >> "{log_path}"\r\n')
                            sf.write(f') else (\r\n')
                            sf.write(f'  echo %DATE% %TIME% - [UPDATE] extension installed OK >> "{log_path}"\r\n')
                            sf.write(f')\r\n')
                            sf.write(f'echo %DATE% %TIME% - [UPDATE] launching LibreOffice >> "{log_path}"\r\n')
                            sf.write(f'start "" "{soffice_path}"\r\n')
                            sf.write(f'del "{stable_oxt}" 2>nul\r\n')
                            sf.write(f'del "{install_script}" 2>nul\r\n')
                        self._pending_install_script = install_script
                    else:
                        # macOS / Linux
                        # Capture current document path to reopen after update
                        _doc_path = ""
                        try:
                            _desktop = self.ctx.getServiceManager().createInstanceWithContext(
                                "com.sun.star.frame.Desktop", self.ctx
                            )
                            _doc = _desktop.getCurrentComponent() if _desktop else None
                            if _doc and hasattr(_doc, "getURL") and _doc.getURL():
                                from urllib.parse import unquote, urlparse
                                _parsed = urlparse(_doc.getURL())
                                if _parsed.scheme == "file":
                                    _doc_path = unquote(_parsed.path)
                        except Exception:
                            pass
                        soffice_bin = os.path.join(os.path.dirname(unopkg), "soffice")
                        if sys_name == "Darwin":
                            if _doc_path:
                                relaunch_cmd = f'"{soffice_bin}" "{_doc_path}" &'
                            else:
                                relaunch_cmd = f'"{soffice_bin}" --writer &'
                            wait_cmd = "while pgrep -x soffice >/dev/null 2>&1 || pgrep -x oosplash >/dev/null 2>&1; do sleep 1; done"
                        else:
                            relaunch_cmd = f'"{soffice_bin}" &' if os.path.isfile(soffice_bin) else "libreoffice &"
                            if _doc_path:
                                relaunch_cmd = f'"{soffice_bin}" "{_doc_path}" &' if os.path.isfile(soffice_bin) else f'libreoffice "{_doc_path}" &'
                            wait_cmd = "while pgrep -x soffice >/dev/null 2>&1; do sleep 1; done"
                        install_script = os.path.join(stable_dir, "mirai_update.sh")
                        with open(install_script, "w") as sf:
                            sf.write("#!/bin/bash\n")
                            sf.write(f'LOG="{log_path}"\n')
                            sf.write(f'echo "$({_ts}) - [UPDATE] script started" >> "$LOG"\n')
                            sf.write(f'{wait_cmd}\n')
                            sf.write(f'echo "$({_ts}) - [UPDATE] LO quit detected" >> "$LOG"\n')
                            sf.write("sleep 5\n")
                            sf.write(f'"{unopkg}" remove fr.gouv.interieur.mirai 2>/dev/null || true\n')
                            sf.write(f'echo "$({_ts}) - [UPDATE] old extension removed" >> "$LOG"\n')
                            sf.write(f'"{unopkg}" add --force --suppress-license "{stable_oxt}"\n')
                            sf.write(f'RC=$?\n')
                            sf.write(f'if [ "$RC" -eq 0 ]; then\n')
                            sf.write(f'  echo "$({_ts}) - [UPDATE] extension installed OK" >> "$LOG"\n')
                            sf.write(f'else\n')
                            sf.write(f'  echo "$({_ts}) - [UPDATE] unopkg add FAILED rc=$RC" >> "$LOG"\n')
                            sf.write(f'fi\n')
                            sf.write("sync\n")
                            sf.write("sleep 3\n")
                            sf.write(f'echo "$({_ts}) - [UPDATE] launching LibreOffice" >> "$LOG"\n')
                            sf.write(f'{relaunch_cmd}\n')
                            sf.write(f'rm -f "{stable_oxt}" "{install_script}"\n')
                        os.chmod(install_script, 0o755)
                        self._pending_install_script = install_script
                    installed = True
                    log_to_file(f"_perform_update: install staged for version={target_version}")
                except Exception as pkg_err:
                    log_to_file(f"_perform_update: unopkg error: {pkg_err}")
            if not installed:
                self._report_update_status(campaign_id, "failed", version_before, "", "install failed")
                return

            # Report success
            self._report_update_status(campaign_id, "installed", version_before, target_version)

            # Wait for enrollment wizard to finish and let user settle in
            _wait_start = time.time()
            _max_wait = 120  # max 2 min
            while time.time() - _wait_start < _max_wait:
                with type(self)._enrollment_wizard_lock_cls:
                    if not type(self)._enrollment_wizard_active_cls:
                        break
                time.sleep(1)
            # Extra grace period so the user isn't interrupted immediately
            time.sleep(30)
            log_to_file("_perform_update: showing update dialog to user")

            # Ask user BEFORE launching the install script
            user_wants_restart = False
            try:
                desktop = self.ctx.getServiceManager().createInstanceWithContext(
                    "com.sun.star.frame.Desktop", self.ctx
                )
                active_frame = desktop.getCurrentFrame() if desktop else None
                if active_frame:
                    toolkit = self.ctx.getServiceManager().createInstance("com.sun.star.awt.Toolkit")
                    parent = active_frame.getContainerWindow()
                    msg_text = (
                        f"MIrAI {target_version} est prÃªt.\n\n"
                        "Pour en profiter, LibreOffice doit redÃ©marrer.\n\n"
                        "RedÃ©marrer maintenant ?\n\n"
                        "(Si vous choisissez Non, la mise Ã  jour sera\n"
                        "reproposÃ©e plus tard. Vous pouvez aussi la\n"
                        "lancer depuis le menu MIrAI â†’ Ã€ proposâ€¦)"
                    )
                    if urgency == "critical":
                        msg_text = (
                            f"Une nouvelle version de MIrAI ({target_version})\n"
                            "avec des amÃ©liorations importantes est prÃªte.\n\n"
                            "RedÃ©marrer LibreOffice maintenant ?\n\n"
                            "(Si vous choisissez Non, la mise Ã  jour sera\n"
                            "reproposÃ©e plus tard. Vous pouvez aussi la\n"
                            "lancer depuis le menu MIrAI â†’ Ã€ proposâ€¦)"
                        )
                    msgbox = toolkit.createMessageBox(
                        parent,
                        4,  # MessageBoxType.QUERYBOX
                        MSG_BUTTONS.BUTTONS_YES_NO,
                        "MIrAI â€” Mise Ã  jour",
                        msg_text
                    )
                    answer = msgbox.execute()
                    user_wants_restart = (answer == 2)  # YES
            except Exception as notify_err:
                log_to_file(f"_perform_update: notification error (non-fatal): {notify_err}")

            if user_wants_restart:
                # NOW launch the install script and quit LO
                log_to_file("_perform_update: user accepted restart, launching install script")
                try:
                    install_script = self._pending_install_script
                    if install_script and os.path.isfile(install_script):
                        import platform as _pf
                        if _pf.system() == "Windows":
                            try:
                                subprocess.Popen(["cmd", "/c", "start", "/min", "", install_script], close_fds=True)
                            except Exception:
                                subprocess.Popen(["cmd", "/c", install_script])
                        else:
                            subprocess.Popen(["bash", install_script], start_new_session=True)
                        # terminate() must run on the main thread to avoid
                        # macOS autolayout crashes â€” schedule it via UNO timer
                        self._terminate_on_main_thread()
                    else:
                        log_to_file("_perform_update: install script not found, skipping")
                except Exception as launch_err:
                    log_to_file(f"_perform_update: failed to launch install script: {launch_err}")
            else:
                log_to_file("_perform_update: user postponed restart")

            # Send telemetry
            self._send_telemetry("ExtensionUpdated", {
                "version_after": target_version,
                "campaign_id": str(campaign_id) if campaign_id is not None else "",
                "urgency": urgency,
            })

        except Exception as e:
            log_to_file(f"_perform_update: error: {e}")
            self._report_update_status(campaign_id, "failed", version_before, "", str(e))
        finally:
            # Clean up temp file (unless deferred â€” kept for restart)
            if tmp_path and urgency != "deferred":
                try:
                    os.unlink(tmp_path)
                except Exception:
                    pass

    def _restart_libreoffice(self):
        """Quit LibreOffice and relaunch it."""
        try:
            desktop = self.ctx.ServiceManager.createInstanceWithContext(
                "com.sun.star.frame.Desktop", self.ctx)
            if desktop:
                # Schedule relaunch before quitting
                import subprocess
                soffice = None
                for candidate in [
                    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
                    os.path.expanduser("~/Applications/LibreOffice.app/Contents/MacOS/soffice"),
                ]:
                    if os.path.isfile(candidate):
                        soffice = candidate
                        break
                if soffice:
                    # Detached process that waits 2s then launches LO
                    subprocess.Popen(
                        ["bash", "-c", f"sleep 2 && open -a LibreOffice"],
                        start_new_session=True,
                    )
                self._terminate_on_main_thread()
        except Exception as e:
            log_to_file(f"_restart_libreoffice error: {e}")

    def _terminate_on_main_thread(self):
        """Quit LibreOffice without calling desktop.terminate() from a background thread.

        desktop.terminate() from a non-main thread corrupts the macOS
        autolayout engine (NSISEngine assertion).  Instead, we send SIGTERM
        to the soffice process â€” macOS delivers the signal on the main thread,
        which triggers a clean shutdown identical to Cmd+Q.
        On Windows we fall back to desktop.terminate() (no autolayout issue).
        """
        import platform as _pf
        if _pf.system() in ("Darwin", "Linux"):
            try:
                import signal
                os.kill(os.getpid(), signal.SIGTERM)
                log_to_file("_terminate_on_main_thread: SIGTERM sent to self")
            except Exception as e:
                log_to_file(f"_terminate_on_main_thread: SIGTERM failed ({e}), falling back to terminate()")
                try:
                    desktop = self.ctx.getServiceManager().createInstanceWithContext(
                        "com.sun.star.frame.Desktop", self.ctx)
                    if desktop:
                        desktop.terminate()
                except Exception:
                    pass
        else:
            # Windows: no autolayout issue, direct terminate is fine
            try:
                desktop = self.ctx.getServiceManager().createInstanceWithContext(
                    "com.sun.star.frame.Desktop", self.ctx)
                if desktop:
                    desktop.terminate()
                log_to_file("_terminate_on_main_thread: terminate() called (Windows)")
            except Exception as e:
                log_to_file(f"_terminate_on_main_thread: terminate error: {e}")

    def _report_update_status(self, campaign_id, status, version_before, version_after, error_detail=""):
        """Report update status back to device-management server."""
        base_url = str(self._get_config_from_file("bootstrap_url", "")).strip().rstrip("/")
        if not base_url:
            return
        endpoint = base_url + "/update/status"
        client_uuid = str(self._ensure_plugin_uuid() or "")

        import json
        payload = {
            "campaign_id": campaign_id,
            "client_uuid": client_uuid,
            "status": status,
            "version_before": version_before,
            "version_after": version_after,
            "error_detail": error_detail,
        }

        # Retry 3 times with backoff
        for attempt in range(3):
            try:
                data = json.dumps(payload).encode("utf-8")
                headers = {"Content-Type": "application/json"}
                access_token = str(self._get_config_from_file("access_token", "") or "")
                if access_token:
                    headers["Authorization"] = f"Bearer {access_token}"
                req = urllib.request.Request(endpoint, data=data, headers=_with_user_agent(headers))
                with self._urlopen(req, context=self.get_ssl_context(), timeout=10) as resp:
                    resp.read()
                log_to_file(f"Update status reported: {status} campaign={campaign_id}")
                return
            except Exception as e:
                log_to_file(f"Update status report attempt {attempt+1}/3 failed: {e}")
    def _ensure_device_management_state_async(self):
        def _worker():
            try:
                self._ensure_device_management_state()
            except Exception as exc:
                log_to_file(f"Failed to initialize device management (async): {str(exc)}")

        threading.Thread(target=_worker, daemon=True).start()

    def _ensure_device_management_state_with_dialog(self):
        """Enrollment feedback is now handled inside the wizard â€” delegates to async."""
        self._ensure_device_management_state_async()

    def _ensure_device_management_state(self):
        if not self._device_management_enabled():
            return
        config_data = self._fetch_config()
        if not config_data:
            return
        try:
            self._sync_keycloak_from_config(config_data)
        except Exception:
            pass

        access_token = self._ensure_access_token(config_data, interactive=False)
        keycloak = self._keycloak_config(config_data)
        userinfo_endpoint = self._keycloak_endpoint(
            keycloak,
            "userinfo_endpoint",
            "userinfoEndpoint",
            "user_info_endpoint",
            "userInfoEndpoint",
            "userinfo"
        )
        email = self._token_email(access_token, userinfo_endpoint) if access_token else None
        if not email:
            log_to_file("Device management token email verification failed")
            return

        bootstrap_url = str(self._get_config_from_file("bootstrap_url", "") or "").strip().rstrip("/")
        settings = self._select_settings(config_data) if isinstance(config_data, dict) else {}

        enroll_endpoint = ""
        sources = []
        if isinstance(settings, dict):
            sources.append(settings)
        if isinstance(config_data, dict):
            sources.append(config_data)

        for source in sources:
            endpoints = source.get("endpoints", {})
            if isinstance(endpoints, dict):
                enroll_endpoint = str(
                    endpoints.get("enroll")
                    or endpoints.get("enroll_endpoint")
                    or endpoints.get("enrollEndpoint")
                    or ""
                ).strip()
            if enroll_endpoint:
                break
            enroll_endpoint = str(
                source.get("enroll")
                or source.get("enroll_endpoint")
                or source.get("enrollEndpoint")
                or ""
            ).strip()
            if enroll_endpoint:
                break

        if enroll_endpoint.startswith("/") and bootstrap_url:
            enroll_endpoint = bootstrap_url + enroll_endpoint
        if not enroll_endpoint and bootstrap_url:
            enroll_endpoint = bootstrap_url + "/enroll"
            log_to_file(f"Device management enroll endpoint fallback applied: {enroll_endpoint}")

        if not enroll_endpoint:
            return

        if self._as_bool(self._get_config_from_file("enrolled", False)):
            return

        inner = config_data.get("config", {}) if isinstance(config_data, dict) else {}
        device_name = (
            config_data.get("device_name")
            or config_data.get("deviceName")
            or inner.get("device_name")
            or inner.get("deviceName")
            or self._get_config_from_file("device_name", "")
        )
        plugin_uuid = self._ensure_extension_uuid()

        enroll_payload = {
            "device_name": device_name,
            "plugin_uuid": plugin_uuid,
            "email": email
        }
        log_to_file(f"Device management enroll payload: device_name={device_name} plugin_uuid={plugin_uuid} email={email} has_token={bool(access_token)} endpoint={enroll_endpoint}")
        try:
            json_data = json.dumps(enroll_payload).encode("utf-8")
            headers = {"Content-Type": "application/json"}
            if access_token:
                headers["Authorization"] = f"Bearer {access_token}"
            request = urllib.request.Request(enroll_endpoint, data=json_data, headers=_with_user_agent(headers))
            request.get_method = lambda: 'POST'
            with self._urlopen(request, context=self.get_ssl_context(), timeout=10) as response:
                raw = response.read().decode("utf-8", errors="ignore")
            relay_client_id = ""
            relay_client_key = ""
            relay_expires_at = 0
            try:
                payload = json.loads(raw) if raw else {}
                if isinstance(payload, dict):
                    relay = payload.get("relay") if isinstance(payload.get("relay"), dict) else {}
                    relay_client_id = str(
                        payload.get("relayClientId")
                        or relay.get("client_id")
                        or ""
                    ).strip()
                    relay_client_key = str(
                        payload.get("relayClientKey")
                        or relay.get("client_key")
                        or ""
                    ).strip()
                    relay_expires = payload.get("relayKeyExpiresAt") or relay.get("expires_at") or 0
                    try:
                        relay_expires_at = int(relay_expires)
                    except Exception:
                        relay_expires_at = 0
            except Exception:
                pass
            if relay_client_id and relay_client_key:
                self.set_config("relay_client_id", relay_client_id)
                self.set_config("relay_client_key", relay_client_key)
                if relay_expires_at > 0:
                    self.set_config("relay_key_expires_at", relay_expires_at)
                log_to_file("Device management enroll succeeded with relay credentials")
                # Immediately fetch config with new relay creds to sync LLM token
                try:
                    self._fetch_config(force=True)
                except Exception as _e:
                    log_to_file(f"Post-enroll config refresh failed: {_e}")
            else:
                log_to_file("Device management enroll succeeded without relay credentials")
            self.set_config("enrolled", True)
        except Exception as e:
            error_body = ""
            if hasattr(e, "read"):
                try:
                    error_body = e.read().decode("utf-8", errors="ignore")
                except Exception:
                    pass
            log_to_file(f"Device management enroll failed: {str(e)} body={error_body}")

    def _get_openwebui_access_token(self):
        if not self._device_management_enabled():
            return ""
        config_data = self._fetch_config() or {}
        token = self._ensure_access_token(config_data, interactive=False) or ""
        if token:
            return token
        fallback_token = str(self._get_config_from_file("access_token", "")).strip()
        if fallback_token and not self._token_is_expired(fallback_token):
            log_to_file("Using local cached access_token (DM config unavailable)")
            return fallback_token
        return ""

    def _effective_api_token(self, preferred_token=""):
        token = str(preferred_token or "").strip()
        if token:
            return token
        return str(self._get_openwebui_access_token() or "").strip()

    def _schedule_enrollment_check(self):
        """Deferred enrollment check â€” fires ~3s after init to let UI start."""
        def _deferred_enrollment():
            try:
                if type(self)._enrollment_dismissed_cls:
                    return
                if not self._needs_first_enrollment():
                    log_to_file("[ENROLL] Auto-check: already enrolled, skipping wizard")
                    return
                with type(self)._enrollment_wizard_lock_cls:
                    if type(self)._enrollment_wizard_active_cls:
                        log_to_file("[ENROLL] Auto-check: wizard already running, skipping")
                        return
                    type(self)._enrollment_wizard_active_cls = True
                try:
                    log_to_file("[ENROLL] Auto-check: first enrollment needed, launching wizard")
                    if not self._run_first_enrollment():
                        type(self)._enrollment_dismissed_cls = True
                        log_to_file("[ENROLL] Auto-check: wizard cancelled by user")
                    else:
                        log_to_file("[ENROLL] Auto-check: enrollment succeeded")
                finally:
                    type(self)._enrollment_wizard_active_cls = False
            except Exception as e:
                log_to_file(f"[ENROLL] Auto-check failed: {str(e)}")

        timer = threading.Timer(3.0, _deferred_enrollment)
        timer.daemon = True
        timer.start()

    def _needs_first_enrollment(self):
        """Check if user needs first-time enrollment (not yet enrolled)."""
        try:
            # No enrollment needed if device management is disabled
            if not self._device_management_enabled():
                return False
            enrolled = self._as_bool(self._get_config_from_file("enrolled", False))
            if enrolled:
                return False
            access_token = str(self._get_config_from_file("access_token", "")).strip()
            if access_token and not self._token_is_expired(access_token):
                return False
            return True
        except Exception:
            return False

    def _run_first_enrollment(self):
        """Run the first-time enrollment: wizard â†’ fetch config â†’ auth flow."""
        log_to_file("First enrollment detected, starting wizard flow")
        try:
            self._schedule_config_refresh(force=True, reason="first_enrollment")
            time.sleep(1)
        except Exception:
            pass
        config_data = self._fetch_config(force=True)
        if not config_data:
            log_to_file("First enrollment: config fetch failed")
            return False
        try:
            self._sync_keycloak_from_config(config_data)
        except Exception:
            pass
        access_token = self._ensure_access_token(config_data, interactive=True)
        if access_token:
            log_to_file("First enrollment: auth succeeded")
            self._send_telemetry("EnrollSuccess", {"status": "ok"})
            return True
        log_to_file("First enrollment: auth flow canceled or failed")
        self._send_telemetry("EnrollFailed", {"status": "canceled"})
        return False

