import sys
import unohelper
import officehelper
import time
import threading
import uno
import os
try:
    from com.sun.star.task import XJobExecutor, XJob
except ImportError:
    class _S1: pass
    class _S2: pass
    XJobExecutor = _S1
    XJob = _S2

from .constants import log_to_file, set_user_agent, get_user_agent
from .mixins.telemetry_mixin import TelemetryMixin
from .mixins.http_mixin import HttpMixin
from .mixins.config_mixin import ConfigMixin
from .mixins.auth_mixin import AuthMixin
from .mixins.device_management_mixin import DeviceManagementMixin
from .mixins.llm_mixin import LlmMixin
from .mixins.ui_mixin import UiMixin
from .menu_actions.writer import handle_writer_action
from .menu_actions.calc import handle_calc_action

class MainJob(unohelper.Base, XJobExecutor, XJob, TelemetryMixin, HttpMixin, ConfigMixin, AuthMixin, DeviceManagementMixin, LlmMixin, UiMixin):
    def __init__(self, ctx):
        log_to_file("=== MainJob.__init__ called ===")
        self.ctx = ctx
        self.config_cache = None
        self.config_loaded_at = 0
        self.config_ttl = 300
        self._config_last_failure_at = 0
        self._config_failure_backoff = 30
        self._models_cache = None
        self._models_cache_key = None
        self._models_cache_loaded_at = 0
        self._models_cache_ttl = 60
        self._fetching_config = False
        self._config_refresh_lock = threading.RLock()
        self._config_refresh_in_progress = False
        self._config_refresh_last_started_at = 0
        self._config_async_min_interval = 20
        self._auth_prompt_lock = threading.Lock()
        self._auth_prompt_in_progress = False
        self._auth_prompted_at = 0
        self._config_write_lock = threading.Lock()
        self._edit_dialog = None
        self._resize_dialog = None
        self._formula_dialog = None
        self._formula_dialog_state = None
        self._secure_flow = None
        self._secure_flow_lock = threading.RLock()
        self._secure_flow_init_error = None
        # enrollment flags are class-level (shared across instances)
        self._secure_legacy_fallback_logged = False
        self._last_loaded_ca_bundle = None
        self._last_ca_bundle_error = None
        self._last_logged_ca_bundle_error = None
        # Update & feature toggling (schema_version 2)
        self._features_cache = {}
        # Use class-level flags (shared across instances)
        # update flags are class-level (shared across instances)
        # handling different situations (inside LibreOffice or other process)
        try:
            self.sm = ctx.getServiceManager()
            self.desktop = XSCRIPTCONTEXT.getDesktop()
            self.document = XSCRIPTCONTEXT.getDocument()
            log_to_file("MainJob initialized with XSCRIPTCONTEXT")
        except NameError:
            self.sm = ctx.ServiceManager
            self.desktop = self.ctx.getServiceManager().createInstanceWithContext(
                "com.sun.star.frame.Desktop", self.ctx)
            log_to_file("MainJob initialized without XSCRIPTCONTEXT")

        try:
            path_settings = self.sm.createInstanceWithContext('com.sun.star.util.PathSettings', self.ctx)
            user_config_path = getattr(path_settings, "UserConfig")
            if user_config_path.startswith('file://'):
                user_config_path = str(uno.fileUrlToSystemPath(user_config_path))
            config_file_path = os.path.join(user_config_path, "config.json")
            log_to_file(f"Profile config path: {config_file_path}")
        except Exception as e:
            log_to_file(f"Failed to resolve profile config path: {str(e)}")
        
        # Initialise User-Agent with real plugin + LibreOffice versions
        try:
            set_user_agent(self._get_extension_version(), self._get_lo_version())
            log_to_file(f"User-Agent set to: {get_user_agent()}")
        except Exception as e:
            log_to_file(f"Failed to set User-Agent: {str(e)}")

        # Send telemetry trace on extension load
        try:
            self._ensure_extension_uuid()
            self._ensure_plugin_uuid()
            self._warmup_secure_flow_async()
            self._trigger_source = "auto"
            self._send_telemetry("ExtensionLoaded", {
                "event.type": "extension_loaded",
                "extension.context": "libreoffice_writer",
            })
        except Exception as e:
            log_to_file(f"Failed to send extension load telemetry: {str(e)}")

        try:
            self._ensure_device_management_state_async()
        except Exception as e:
            log_to_file(f"Failed to initialize device management: {str(e)}")

        # Proxy consistency check removed â€” proxy is configured via
        # bootstrap or the Settings dialog, no startup prompt needed.

        # Auto-launch enrollment wizard on first use (deferred to let UI init)
        try:
            self._schedule_enrollment_check()
        except Exception as e:
            log_to_file(f"Failed to schedule enrollment check: {str(e)}")
    def execute(self, args):
        """XJob.execute â€” called automatically by Jobs framework on document open."""
        log_to_file("=== XJob.execute called (document opened) ===")
        # __init__ already scheduled the enrollment check via _schedule_enrollment_check
        # Nothing else needed here â€” the timer handles the wizard auto-launch.
        return

    def trigger(self, args):
        # Parse &src= suffix if present (menu, toolbar, key)
        if "&src=" in args:
            action, source = args.split("&src=", 1)
        else:
            action, source = args, "user"
        self._trigger_source = source
        self._log(f"=== trigger called: action={action} src={source} ===")
        try:
            self._schedule_config_refresh(force=True, reason=f"trigger:{action}")
        except Exception:
            pass

        # Wait for any in-progress config fetch to finish (e.g. from __init__)
        # so the trigger has access to config/token for LLM calls
        if self._fetching_config and not self.config_cache:
            log_to_file(f"trigger: waiting for config fetch to complete before {action}")
            _t0 = time.time()
            while self._fetching_config and time.time() - _t0 < 15:
                time.sleep(0.3)
            if self.config_cache:
                log_to_file("trigger: config now available")
            else:
                log_to_file("trigger: config still unavailable after wait")

        # First-time enrollment: intercept before any action
        # Informational/navigation actions bypass enrollment check
        _enrollment_bypass = {"Documentation", "OpenmiraiWebsite", "settings", "proxy_settings", "AboutDialog"}
        if action not in _enrollment_bypass and not MainJob._enrollment_dismissed_cls and self._needs_first_enrollment():
            with MainJob._enrollment_wizard_lock_cls:
                if MainJob._enrollment_wizard_active_cls:
                    log_to_file("[ENROLL] Trigger: wizard already running, skipping")
                    return
                MainJob._enrollment_wizard_active_cls = True
            try:
                if not self._run_first_enrollment():
                    MainJob._enrollment_dismissed_cls = True
                    return
            finally:
                MainJob._enrollment_wizard_active_cls = False

        desktop = self.ctx.ServiceManager.createInstanceWithContext(
            "com.sun.star.frame.Desktop", self.ctx)
        model = desktop.getCurrentComponent()
        self._log(f"Current component type: {type(model)}")

        if handle_writer_action(self, action, model):
            return

        if handle_calc_action(self, action, model):
            return

# Starting from Python IDE
def main():
    try:
        ctx = XSCRIPTCONTEXT
    except NameError:
        ctx = officehelper.bootstrap()
        if ctx is None:
            print("ERROR: Could not bootstrap default Office.")
            sys.exit(1)
    job = MainJob(ctx)
    job.trigger("hello")
# Starting from command line
if __name__ == "__main__":
    main()
# pythonloader loads a static g_ImplementationHelper variable
log_to_file("=== Loading mirai extension module ===")
g_ImplementationHelper = unohelper.ImplementationHelper()
g_ImplementationHelper.addImplementation(
    MainJob,  # UNO object class
    "fr.gouv.interieur.mirai.do",  # implementation name
    ("com.sun.star.task.JobExecutor", "com.sun.star.task.Job"), )  # implemented services
log_to_file("=== mirai extension registered successfully ===")
# vim: set shiftwidth=4 softtabstop=4 expandtab:
