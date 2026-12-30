from __future__ import annotations
import copy
import logging
import os
import webbrowser
import threading
from functools import lru_cache
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

from .nl_sgtk_version_check import notify_if_update_available
from .user_cache import update_user_cache
from . import session_env as _session_env
from .session_env import (
    ApplicationClient, TrackerAuthenticationError, TrackerSessionExpiredError,
)

import sgtk
from shotgun_api3 import shotgun
import re
from urllib.parse import parse_qs, urlparse

log = logging.getLogger(__name__)

# Keep a module version to align with setup.py
__version__ = "1.12.0.1"

_application_process = _session_env.configured()


def _uses_application_session() -> bool:
    # A dedicated child cannot silently switch to a different account
    # if another dependency clears all credential variables after startup.
    return _application_process or _session_env.configured()


try:
    if not _uses_application_session():
        notify_if_update_available(__version__)
except Exception as exc:
    log.debug("Version update check failed: %s", exc)

# --------------------------------------------------------------------------------------
# Field definitions / constants
# --------------------------------------------------------------------------------------

PROJECT_FIELDS: List[str] = [
    "project.Project.code",
    "project.Project.sg_project_path",
    "project.Project.sg_master_fps",
    "project.Project.sg_master_resolution",
    "project.Project.sg_ocio_config_path",
]

TASK_BASE_FIELDS: List[str] = [
    "entity",
    "sg_status_list",
    "content",
    "step",
    "project",
    "image",
    "start_date",
    "due_date",
]

# Task query also asks for Shot-linked extras (prefixed with entity.Shot.)
TASK_SHOT_FIELDS: List[str] = [
    "entity.Shot.sg_sequence",
    "entity.Shot.assets",
    "entity.Shot.sg_head_in",
    "entity.Shot.sg_tail_out",
    "entity.Shot.sg_scene",
    "entity.Shot.image",
]

SHOT_ENTITY_FIELDS: List[str] = [
    "sg_status_list",
    "code",
    "project",
    "image",
    "sg_sequence",
    "assets",
    "sg_head_in",
    "sg_tail_out",
    "sg_scene",
]

SHOT_ENV_FIELDS: List[str] = [
    "sg_lut_primary",
    "sg_lut_secondary",
    "sg_color_correction_primary",
    "sg_color_correction_secondary",
    "sg_camera_colorspace",
]

ASSET_ENTITY_FIELDS: List[str] = [
    "sg_status_list",
    "code",
    "project",
    "image",
]


ACTIVE_PROJECT_STATUSES: Tuple[str, ...] = ("Active", "Pitch", "Inhouse", "AI")

SHOTGRID_ENV_VAR = "STUDIO_SHOTGUN_LINK"
SCRIPT_NAME_ENV_VAR = "STUDIO_SCRIPT_NAME"
SCRIPT_KEY_ENV_VAR = "STUDIO_SCRIPT_KEY"
SHOTGRID_URL = os.environ.get(SHOTGRID_ENV_VAR)

if not SHOTGRID_URL and not _uses_application_session():
    raise RuntimeError(
        f"Please set the {SHOTGRID_ENV_VAR} environment variable for the ShotGrid link."
    )

DEFAULT_PRODUCT = "NL Hub"

_DETAIL_RE = re.compile(r"/detail/(?P<type>[A-Za-z_]\w*)/(?P<id>\d+)(?:/|$)")
_FRAGMENT_RE = re.compile(r"^(?P<type>[A-Za-z_]\w*)_(?P<id>\d+)$")

# --------------------------------------------------------------------------------------
# Query Helpers (API Hidden)
# --------------------------------------------------------------------------------------

def _sg_get_statuses(sg):
    return sg.find("Status", [], ["code", "name"])

@lru_cache(maxsize=1)
def _status_map():
    sg, user = sgtk_login()
    statuses = _sg_get_statuses(sg)
    return {s.get("code"): s.get("name") for s in statuses}

def _status_name(status_code: str) -> str | None:
    return _status_map().get(status_code)


def _parse_shotgrid_entity(url: str) -> Tuple[Optional[str], Optional[int]]:
    """
    Resolve an entity type and ID from common ShotGrid URL forms.

    Supports detail links, page fragments, and task links that expose a
    ``task_id`` query parameter. Use this helper before requesting entity
    context so callers can accept multiple ShotGrid URL formats.

    Args:
        url: ShotGrid URL to parse. Must be a non-empty, absolute URL.

    Returns:
        tuple: ``(entity_type, entity_id)`` when recognized, otherwise
            ``(None, None)``.

    Notes:
        - ``task_id`` query parameters are honored even when the path is not
          ``/my_tasks`` to support alternate ShotGrid task URLs.
    """
    parsed = urlparse(url)

    match = _DETAIL_RE.search(parsed.path)
    if match:
        return match.group("type"), int(match.group("id"))

    if parsed.fragment:
        match = _FRAGMENT_RE.match(parsed.fragment)
        if match:
            return match.group("type"), int(match.group("id"))

    query = parse_qs(parsed.query)
    task_ids = query.get("task_id")
    if task_ids and task_ids[0].isdigit():
        return "Task", int(task_ids[0])

    return None, None

def _require_positive_int(value: Any, name: str = "id") -> int:
    if not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer.")
    return value


def _merge_project_meta(target: Dict[str, Any]) -> Dict[str, Any]:
    """
    Normalize / copy project metadata into consistent keys.
    Mutates and returns `target`.
    """
    project = target.get("project") or {}
    if isinstance(project, dict):
        # Ensure project.code is present (ShotGrid often returns it via project.Project.code)
        code = target.get("project.Project.code")
        if code and not project.get("code"):
            project["code"] = code
        target["project"] = project

    # Copy commonly used project meta to flatter keys too (optional but convenient)
    if target.get("project.Project.sg_project_path"):
        target["sg_project_path"] = target["project.Project.sg_project_path"]
    if target.get("project.Project.sg_master_fps"):
        target["sg_master_fps"] = target["project.Project.sg_master_fps"]

    res = target.get("project.Project.sg_master_resolution")
    left = None
    right = None

    if res and isinstance(res, str):
        match = re.search(r'^(\d+)\s*x\s*(\d+)$', res)
        if match:
            left = int(match.group(1))
            right = int(match.group(2))

    target['master_resolution_width'] = left
    target['master_resolution_height'] = right

    return target


def _task_to_compact_dict(
    task_row: Dict[str, Any], storages: Optional[List[Dict[str, Any]]] = None
) -> Dict[str, Any]:
    """
    Convert a Task row returned from sg.find into a consistent, compact dict
    your UI/tools can depend on.

    Notes:
      - Keeps a handful of base fields
      - Adds `fps`, `project_path`
      - If entity is Shot, adds shot-specific context fields
    """
    # ShotGrid returns ``id`` and ``type`` on entity rows without requiring
    # them in the requested field list. Preserve that stable identity so a
    # selected compact row can be resolved directly with get_task_context().
    out: Dict[str, Any] = {
        "id": task_row.get("id"),
        "type": task_row.get("type") or "Task",
    }
    out.update({k: task_row.get(k) for k in TASK_BASE_FIELDS})

    # project meta
    out["fps"] = task_row.get("project.Project.sg_master_fps")
    out["project_path"] = task_row.get("project.Project.sg_project_path")
    ocio_config_path = task_row.get("project.Project.sg_ocio_config_path")
    if ocio_config_path and storages:
        ocio_config_path = verify_path(ocio_config_path, storages)
    out["ocio_config_path"] = ocio_config_path
    out["env"] = {
        "SHOT_LUT_PRIMARY": "",
        "SHOT_LUT_SECONDARY": "",
        "SHOT_CC_PRIMARY": "",
        "SHOT_CC_SECONDARY": "",
        "SHOT_CAMERA_CS": "",
    }
    res = task_row.get("project.Project.sg_master_resolution")
    left = None
    right = None

    if res and isinstance(res, str):
        match = re.search(r'^(\d+)\s*x\s*(\d+)$', res)
        if match:
            left = int(match.group(1))
            right = int(match.group(2))

    out['master_resolution_width'] = left
    out['master_resolution_height'] = right


    project = out.get("project") or {}
    if isinstance(project, dict):
        project_code = task_row.get("project.Project.code")
        if project_code:
            project["code"] = project_code
        out["project"] = project

    # entity context
    entity = out.get("entity")
    is_shot = isinstance(entity, dict) and entity.get("type") == "Shot"

    if is_shot:
        out["assets"] = task_row.get("entity.Shot.assets") or []
        out["first_frame"] = task_row.get("entity.Shot.sg_head_in")
        out["last_frame"] = task_row.get("entity.Shot.sg_tail_out")
        out["sequence"] = task_row.get("entity.Shot.sg_sequence")
        out["scene"] = task_row.get("entity.Shot.sg_scene")

        # If task image is missing, fall back to shot image
        if not out.get("image"):
            out["image"] = task_row.get("entity.Shot.image") or out.get("image")

        env = out["env"]
        if out.get("ocio_config_path"):
            entity = task_row.get("entity")
            if entity and entity.get("type") == "Shot" and entity.get("id"):
                env_entity = task_row.get("_shot_env") or {}
                env["SHOT_LUT_PRIMARY"] = env_entity.get("sg_lut_primary") or ""
                env["SHOT_LUT_SECONDARY"] = env_entity.get("sg_lut_secondary") or ""
                env["SHOT_CC_PRIMARY"] = env_entity.get("sg_color_correction_primary") or ""
                env["SHOT_CC_SECONDARY"] = env_entity.get("sg_color_correction_secondary") or ""
                env["SHOT_CAMERA_CS"] = env_entity.get("sg_camera_colorspace") or ""
    else:
        out.update(
            {
                "assets": [],
                "first_frame": None,
                "last_frame": None,
                "sequence": None,
                "scene": None,
            }
        )

    return out


def _entity_fields(entity_type: str) -> List[str]:
    """
    Returns the fields list for find_one of supported entities.
    """
    if entity_type == "Task":
        return TASK_BASE_FIELDS + PROJECT_FIELDS + TASK_SHOT_FIELDS
    if entity_type == "Shot":
        return SHOT_ENTITY_FIELDS + PROJECT_FIELDS
    if entity_type == "Asset":
        return ASSET_ENTITY_FIELDS + PROJECT_FIELDS
    raise ValueError(f"Unsupported entity type: {entity_type}")


def _fetch_entity_context(
    sg,
    entity_type: str,
    entity_id: int,
) -> Optional[Dict[str, Any]]:
    """
    Generic context fetcher for Task / Shot / Asset.
    """
    _require_positive_int(entity_id, "entity_id")

    fields = _entity_fields(entity_type)
    row = sg.find_one(entity_type, [["id", "is", entity_id]], fields)
    if not row:
        return None

    _merge_project_meta(row)
    _hydrate_entity_env(sg, row, entity_type)

    if 'sg_status_list' in row.keys():
        row['sg_status_list'] = _status_name(row['sg_status_list'])
    return row


def _empty_env_map() -> Dict[str, str]:
    return {
        "SHOT_LUT_PRIMARY": "",
        "SHOT_LUT_SECONDARY": "",
        "SHOT_CC_PRIMARY": "",
        "SHOT_CC_SECONDARY": "",
        "SHOT_CAMERA_CS": "",
    }


def _hydrate_entity_env(sg, row: Dict[str, Any], entity_type: str) -> None:
    """
    Populate row["env"] for parsed entity contexts and normalize ocio path.
    """
    row["env"] = _empty_env_map()

    ocio_config_path = row.get("project.Project.sg_ocio_config_path")
    if ocio_config_path:
        storages = get_storages(sg=sg)
        row["project.Project.sg_ocio_config_path"] = verify_path(ocio_config_path, storages)

    shot_id: Optional[int] = None
    if entity_type == "Task":
        entity = row.get("entity")
        if isinstance(entity, dict) and entity.get("type") == "Shot":
            shot_id = entity.get("id")
    elif entity_type == "Shot":
        shot_id = row.get("id")

    if not shot_id or not row.get("project.Project.sg_ocio_config_path"):
        return

    shot_row = sg.find_one("Shot", [["id", "is", shot_id]], SHOT_ENV_FIELDS) or {}
    row["env"]["SHOT_LUT_PRIMARY"] = shot_row.get("sg_lut_primary") or ""
    row["env"]["SHOT_LUT_SECONDARY"] = shot_row.get("sg_lut_secondary") or ""
    row["env"]["SHOT_CC_PRIMARY"] = shot_row.get("sg_color_correction_primary") or ""
    row["env"]["SHOT_CC_SECONDARY"] = shot_row.get("sg_color_correction_secondary") or ""
    row["env"]["SHOT_CAMERA_CS"] = shot_row.get("sg_camera_colorspace") or ""


def _project_fields() -> List[str]:
    return [
        "code",
        "name",
        "sg_status",
        "is_template",
        "sg_project_path",
        "sg_master_fps",
        "sg_master_resolution",
        "image",
    ]


def _script_credentials() -> Tuple[Optional[str], Optional[str]]:
    """Return script user credentials from environment variables if both are set."""
    script_name = os.environ.get(SCRIPT_NAME_ENV_VAR)
    script_key = os.environ.get(SCRIPT_KEY_ENV_VAR)

    if script_name:
        script_name = script_name.strip()
    if script_key:
        script_key = script_key.strip()

    if script_name and script_key:
        return script_name, script_key
    return None, None


def _script_login(base_url: str = SHOTGRID_URL) -> Tuple[shotgun.Shotgun, Dict[str, Any]]:
    """Authenticate using script credentials and return a ShotGrid connection + synthetic user dict."""
    script_name, script_key = _script_credentials()
    if not script_name or not script_key:
        raise RuntimeError(
            f"Both {SCRIPT_NAME_ENV_VAR} and {SCRIPT_KEY_ENV_VAR} must be set for script authentication."
        )

    sg = shotgun.Shotgun(base_url, script_name=script_name, api_key=script_key)

    if not validate_connection(sg):
        raise RuntimeError("Script auth test failed: connection works but query returned no results.")

    script_user = {
        "type": "ApiUser",
        "id": None,
        "name": script_name,
        "_login": script_name,
    }
    return sg, script_user


# --------------------------------------------------------------------------------------
# Shotgun Toolkit helpers (public but technical)
# --------------------------------------------------------------------------------------

def get_user():
    """
    Return the user, login if needed.
    The return value is 
    {
        "type" : "HumanUser"
        "id" : 123,
        "name" : "John Doe",
        "_login": "johndoe"    
    }    
    """
    sg, user = sgtk_login()
    return user

_session_cache_lock = threading.Lock()
_session_cache_epoch = 0
_session_renewal_lock = threading.Lock()


def _session_cache_generation() -> int:
    """Read the process-local revision used to retire owned connections."""
    with _session_cache_lock:
        return _session_cache_epoch


def invalidate_session_cache() -> None:
    """Retire cached clients without changing saved SGTK credentials.

    Call after a request reports rejected credentials or after an external
    login updates the SGTK cache. Already returned clients cannot be changed;
    callers must acquire a new connection before retrying their operation.

    Side Effects:
        Clears process-local login and status caches and advances their
        revision. Provider-owned clients are replaced on their next use.
        Performs no network requests, disk writes or interactive login.
    """
    global _session_cache_epoch
    with _session_cache_lock:
        _session_cache_epoch += 1
        _sgtk_login_cached.cache_clear()
        _status_map.cache_clear()


def _interactive_allowed(allow_interactive: Optional[bool] = None) -> bool:
    if _uses_application_session():
        return False
    if os.getenv("NL_SGTK_ALLOW_INTERACTIVE", "1").lower() in (
            "0", "false", "no"):
        return False
    if allow_interactive is None:
        return threading.current_thread() is threading.main_thread()
    return bool(allow_interactive)


def ensure_sgtk_user(
    base_url: str = SHOTGRID_URL,
    product: str = DEFAULT_PRODUCT,
    *, allow_interactive: Optional[bool] = None,
) -> Optional[sgtk.authentication.ShotgunUser]:
    """
    Return the default SGTK user if available.
    If no default user exists, trigger manual login (browser) and try again.
    """
    if _uses_application_session():
        raise TrackerAuthenticationError(
            "Application sessions cannot use a saved Toolkit user")
    authenticator = sgtk.authentication.ShotgunAuthenticator()

    user = authenticator.get_default_user()
    if user:
        return user
    if not _interactive_allowed(allow_interactive):
        raise TrackerAuthenticationError(
            "ShotGrid authentication required; interactive login is disabled")

    # Trigger interactive login + cache session
    log.info("No default SGTK user found. Launching interactive login for %s", product)
    launch_interactive_login(base_url=base_url, product=product)

    # Try again after caching session
    user = authenticator.get_default_user()

    return user


def _verify_saved_session(host: str, login: str, token: str) -> None:
    """Require disk credentials and the default identity to match approval.

    Raises:
        TrackerAuthenticationError: Toolkit did not persist the approval.
    """
    cache = sgtk.authentication.session_cache
    saved = cache.get_session_data(host, login)
    saved_host = cache.get_current_host() or ""
    saved_login = cache.get_current_user(host) or ""
    same_host = saved_host.rstrip("/").casefold() == host.rstrip("/").casefold()
    if (not token or not saved or saved.get("session_token") != token
            or not same_host
            or saved_login.casefold() != login.casefold()):
        raise TrackerAuthenticationError(
            "Approved Flow session could not be read back from the local "
            "cache. Check local cache access and renew the session again.")


def launch_interactive_login(
    base_url: str = SHOTGRID_URL,
    product: str = DEFAULT_PRODUCT,
    browser_open_callback: Callable[[str], Any] = webbrowser.open,
    *,
    force: bool = False,
) -> None:
    """
    Perform app-session login and cache the session data for SGTK.

    By default, reject worker-thread calls before starting authentication.
    This guard was added for Qt hosts such as Nuke: background operations
    must not start login UI or callbacks that access Qt outside the main
    application thread, where they can hang or crash the host. Instead,
    sign in from the main window and retry the queued operation.

    Set ``force=True`` only when the caller knows the login flow and
    ``browser_open_callback`` are safe in the calling thread, for example
    a browser-only flow in a non-Qt host such as ComfyUI. This bypasses only
    the thread guard; it does not dispatch to the main thread or make Qt
    operations thread-safe. Authentication and session caching still run.

    Raises:
        TrackerAuthenticationError: Interaction is disabled, another browser
            approval is pending, or saved credentials do not match approval.
        RuntimeError: A worker requests login without the explicit bypass.

    Side Effects:
        Saves SGTK credentials and retires process-local clients and statuses
        after approval. A cancelled approval preserves the previous cache.
    """
    if not _interactive_allowed(True):
        raise TrackerAuthenticationError("Interactive login is disabled")
    if not force and threading.current_thread() is not threading.main_thread():
        raise RuntimeError(
            'ShotGrid sign-in is required. Sign in from the main '
            'application window, then retry the queued operation.'
        )
    if not _session_renewal_lock.acquire(blocking=False):
        raise TrackerAuthenticationError(
            "Flow session renewal is already in progress")
    try:
        log.info("Flow session renewal: requesting browser approval")
        session_data = sgtk.authentication.app_session_launcher.process(
            base_url,
            product=product,
            browser_open_callback=browser_open_callback,
        )
        log.info("Flow session renewal: approval received; saving cache")
        try:
            sgtk.authentication.session_cache.cache_session_data(*session_data)
            sgtk.authentication.session_cache.set_current_host(
                host=session_data[0])
            sgtk.authentication.session_cache.set_current_user(
                host=session_data[0], login=session_data[1])
            _verify_saved_session(*session_data[:3])
            log.info("Flow session renewal: approved cache readback verified")
        finally:
            # Even a partially saved approval may replace the token on disk.
            invalidate_session_cache()
    except Exception as error:
        log.warning("Flow session renewal failed (%s)", type(error).__name__)
        raise
    finally:
        _session_renewal_lock.release()


def build_shotgun_connection_from_user(
    user: sgtk.authentication.ShotgunUser,
    base_url: str = SHOTGRID_URL,
    *, allow_interactive: Optional[bool] = None,
) -> shotgun.Shotgun:
    """Build an unverified plain client from a personal SGTK token.

    Args:
        user: SGTK identity providing the saved token and proxy settings.
        base_url: Flow site for the new client.
        allow_interactive: Whether Toolkit may supply the token through its
            connection wrapper. False reads the saved token directly.

    Returns:
        Independent client using the artist's proxy, with lazy connection.

    Raises:
        TrackerAuthenticationError: No saved token is available.

    Notes:
        Construction performs no API validation. Login helpers verify the
        token and identity before returning a usable session.
    """
    if _interactive_allowed(allow_interactive):
        sg_sgtk = user.create_sg_connection()
        token = sg_sgtk.get_session_token()
    else:
        # Toolkit's connection wrapper can renew an expired session via UI.
        # Read the saved token directly and validate with the raw API client.
        getter = getattr(user.impl, "get_session_token", None)
        token = getter() if getter else None
    if not token:
        raise TrackerAuthenticationError("No saved ShotGrid session token")

    return shotgun.Shotgun(
        base_url, session_token=token, connect=False,
        http_proxy=getattr(user, "http_proxy", None),
    )


def validate_connection(sg: shotgun.Shotgun) -> bool:
    """
    Simple sanity test to confirm the token works.
    """
    filters = [["sg_status", "is", "active"]]
    fields = ["name", "project"]
    results = sg.find("Project", filters, fields)
    return bool(results)


def _personal_session(
    base_url: str, product: str,
) -> Tuple[shotgun.Shotgun, Dict[str, Any]]:
    """Verify saved personal credentials without implicit Toolkit renewal.

    Args:
        base_url: Flow site to authenticate against.
        product: Product name used to resolve the cached SGTK identity.

    Returns:
        Plain API client and verified HumanUser in the existing login shape.

    Raises:
        TrackerAuthenticationError: Saved credentials or identity are missing.
        TrackerSessionExpiredError: Flow rejects the saved personal token.
        Exception: Transport and other API failures remain distinguishable.

    Side Effects:
        Reads SGTK's cache and queries Flow with a 10-second HTTP timeout and
        one RPC attempt. Restores normal settings on the returned client.
    """
    try:
        user = ensure_sgtk_user(
            base_url=base_url, product=product, allow_interactive=False)
        if user is None:
            raise TrackerAuthenticationError("No saved Flow artist")
        sg = build_shotgun_connection_from_user(
            user, base_url=base_url, allow_interactive=False)
        timeout = sg.config.timeout_secs
        attempts = sg.config.max_rpc_attempts
        try:
            sg.config.timeout_secs = 10
            sg.config.max_rpc_attempts = 1
            if not validate_connection(sg):
                raise RuntimeError(
                    "User test failed: query returned no active projects")
            sg_user = sg.find_one(
                "HumanUser", [["login", "is", user.login]],
                ["name", "id", "login"],
            )
        finally:
            sg.config.timeout_secs = timeout
            sg.config.max_rpc_attempts = attempts
    except shotgun.AuthenticationFault as error:
        raise TrackerSessionExpiredError(
            "Saved ShotGrid session is invalid or expired") from error
    if (not isinstance(sg_user, dict)
            or sg_user.get("type") != "HumanUser" or not sg_user.get("id")
            or not sg_user.get("login")):
        raise TrackerAuthenticationError(
            "Unable to resolve the current Flow HumanUser")
    sg_user = dict(sg_user)
    login = sg_user.pop("login")
    sg_user["_login"] = login.split("@")[0]
    return sg, sg_user


def renew_session(
    base_url: str = SHOTGRID_URL,
    product: str = DEFAULT_PRODUCT,
    browser_open_callback: Callable[[str], Any] = webbrowser.open,
    *,
    force: bool = False,
) -> Tuple[shotgun.Shotgun, Dict[str, Any]]:
    """Approve and verify one new personal Flow session explicitly.

    Args:
        base_url: Flow site used for browser approval and verification.
        product: Application name displayed during approval.
        browser_open_callback: Browser opener; never pass Qt worker callbacks.
        force: Permit a caller-verified, browser-only worker flow. The global
            noninteractive environment policy still takes precedence.

    Returns:
        Fresh plain API client and verified personal HumanUser.

    Raises:
        TrackerAuthenticationError: Login is disabled or already in progress.
        TrackerSessionExpiredError: Flow rejects the approved token.
        RuntimeError: A worker requests login without the explicit bypass.
        Exception: Approval or verification fails; no second login is opened.

    Side Effects:
        Opens the browser, waits for SGTK approval and updates saved personal
        credentials. Retires cached clients and statuses. Ignores script
        credentials and never retries tracker writes.
    """
    launch_interactive_login(
        base_url=base_url, product=product,
        browser_open_callback=browser_open_callback, force=force,
    )
    return _personal_session(base_url, product)


# --------------------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------------------

def _sgtk_login_uncached(
    base_url: str = SHOTGRID_URL,
    product: str = DEFAULT_PRODUCT,
    *, allow_interactive: Optional[bool] = None,
) -> Tuple[shotgun.Shotgun, Dict[str, Any]]:
    """
    Run ShotGrid login flow and return validated (sg, user).

    If script credentials are available through STUDIO_SCRIPT_NAME and
    STUDIO_SCRIPT_KEY, script authentication is attempted first.
    Falls back to interactive SGTK user authentication when script auth is not
    configured or fails and interaction is allowed. Missing or rejected
    personal sessions receive at most one browser approval attempt.
    """
    script_name, script_key = _script_credentials()
    interactive = _interactive_allowed(allow_interactive)
    if script_name and script_key:
        try:
            return _script_login(base_url=base_url)
        except Exception as exc:
            if not interactive:
                raise
            log.warning("Script login failed, falling back to SGTK user login: %s", exc)

    try:
        return _personal_session(base_url, product)
    except TrackerAuthenticationError:
        if not interactive:
            raise
        log.info("Personal Flow session requires browser approval")
        return renew_session(base_url=base_url, product=product)


@lru_cache(maxsize=1)
def _sgtk_login_cached(
    base_url: str = SHOTGRID_URL,
    product: str = DEFAULT_PRODUCT,
    *, allow_interactive: Optional[bool] = None,
    _generation: int = 0,
) -> Tuple[shotgun.Shotgun, Dict[str, Any]]:
    """Cache a login under its policy and invalidation generation."""
    # Generation separates results from logins still running at invalidation.
    return _sgtk_login_uncached(base_url=base_url, product=product,
                                allow_interactive=allow_interactive)


def sgtk_login(
    base_url: str = SHOTGRID_URL,
    product: str = DEFAULT_PRODUCT,
    *, allow_interactive: Optional[bool] = None,
    raise_on_error: bool = False,
) -> Tuple[Optional[Union[shotgun.Shotgun, ApplicationClient]],
           Optional[Dict[str, Any]]]:
    """Use a scoped application session or an independent ordinary login.

    When an application binding is present, verify it through the local
    broker on every call. Return an ApplicationClient with scoped reads.
    Never fall back to a desktop login, script account or cached session.

    Args:
        base_url: Flow site to authenticate against.
        product: Application name displayed during browser approval.
        allow_interactive: Default to main-thread interaction; False disables
            all login UI. The environment can prohibit interaction globally.
        raise_on_error: Preserve authentication and transport exceptions
            instead of returning the legacy failure tuple.

    Returns:
        Client and user, or (None, None) on failure unless strict mode is set.

    Raises:
        TrackerSessionExpiredError: Strict noninteractive personal login is
            rejected, or approved credentials are rejected on verification.
        Exception: Other strict login failures retain their original type.

    Side Effects:
        Caches successful logins and updates the non-secret local user profile.
        Allowed interactive calls may approve one new personal session.
        Invalidating a session retires the cached source for future calls;
        existing client copies remain caller-owned.
    """
    if _uses_application_session():
        return _session_env.sgtk_login(raise_on_error=raise_on_error)
    try:
        sg, user = _sgtk_login_cached(
            base_url=base_url, product=product,
            allow_interactive=_interactive_allowed(allow_interactive),
            _generation=_session_cache_generation())
        try:
            update_user_cache(sg, user, base_url=base_url)
        except Exception as cache_exc:
            log.warning("Unable to update the local user cache: %s", cache_exc)
        # Keep authentication cached, but give every caller an independent API
        # client. shotgun_api3 connections are not safe to share concurrently.
        return copy.deepcopy(sg), copy.deepcopy(user)
    except Exception as exc:
        invalidate_session_cache()
        # In production you may want narrower exceptions, but keep one catch here for the public API.
        if threading.current_thread() is threading.main_thread():
            log.exception("SGTK/ShotGrid auth failed: %s", exc)
        else:
            log.warning("Background ShotGrid login deferred: %s", exc)
        if raise_on_error:
            if isinstance(exc, shotgun.AuthenticationFault):
                raise TrackerAuthenticationError(
                    "ShotGrid credentials were rejected") from exc
            raise
        return None, None

def get_user_tasks(user: Dict[str, Any], sg=None) -> List[Dict[str, Any]]:
    """
    Gather tasks assigned to a user with important metadata in a stable shape.
    Returns an empty list if none found.

    Args:
        sg: Active ShotGrid API connection.
        user: ShotGrid HumanUser dict (must contain 'id').

    Returns:
        List[dict]: Compact task dictionaries.
    """

    if not sg:
        sg, user = sgtk_login()

    user_id = _require_positive_int(user.get("id"), "user['id']")

    filters = [
        ["task_assignees.HumanUser.id", "is", user_id],
        ["project.Project.sg_status", "in", list(ACTIVE_PROJECT_STATUSES)],
        ["project.Project.is_template", "is", False],
    ]

    fields = TASK_BASE_FIELDS + PROJECT_FIELDS + TASK_SHOT_FIELDS

    rows = sg.find("Task", filters, fields) or []
    storages = get_storages(sg=sg)
    shot_ids = sorted(
        {
            row["entity"]["id"]
            for row in rows
            if isinstance(row.get("entity"), dict)
            and row["entity"].get("type") == "Shot"
            and row["entity"].get("id")
        }
    )
    shot_env_map: Dict[int, Dict[str, Any]] = {}
    if shot_ids:
        shot_rows = sg.find("Shot", [["id", "in", shot_ids]], SHOT_ENV_FIELDS) or []
        shot_env_map = {shot["id"]: shot for shot in shot_rows}

    for row in rows:
        entity = row.get("entity")
        if isinstance(entity, dict) and entity.get("type") == "Shot":
            row["_shot_env"] = shot_env_map.get(entity.get("id"), {})

    return [_task_to_compact_dict(r, storages=storages) for r in rows]


def get_storages(sg=None) -> List[Dict[str, Any]]:
    """
    Return LocalStorage mappings used for cross-platform path normalization.
    """
    if sg:
        return sg.find(
            "LocalStorage",
            [],
            ["code", "windows_path", "linux_path", "mac_path"],
        )
    return _get_storages_cached()


@lru_cache(maxsize=1)
def _get_storages_cached() -> List[Dict[str, Any]]:
    sg, user = sgtk_login()
    return sg.find(
        "LocalStorage",
        [],
        ["code", "windows_path", "linux_path", "mac_path"],
    )


def verify_path(path, storages, system=None):
    """
    Normalize a ShotGrid path to the requested operating-system storage root.

    Use this helper when a path may originate from a different platform than
    the current NL Hub session. The function compares known LocalStorage
    prefixes and rewrites the prefix to the current platform while preserving
    the trailing relative segments.

    Args:
        path: Raw path value from ShotGrid or endpoint payload.
        storages: List of LocalStorage dictionaries containing platform roots.
        system: Optional os.name override (for example ``"nt"`` or ``"posix"``).

    Returns:
        Normalized path that uses forward slashes and platform-correct storage
        prefix when a mapping is available.

    Raises:
        ValueError: If ``path`` is not a string.
        ValueError: If ``storages`` is not a list.

    Side Effects:
        - None.

    Notes:
        - ``os.name`` is used by default to determine the current platform.
        - Storage mappings require both Windows and Linux paths to be defined,
          mirroring legacy NL Hub behavior.
    """
    if type(path) not in [str]:
        raise ValueError("Path is not a string or Path object, cannot be processed!")

    if not isinstance(storages, list):
        raise ValueError("Storages must be a list of dictionaries.")

    platform_map = {
        "nt": "windows",
        "posix": "linux" if os.name != "darwin" else "mac",
    }
    if system:
        current_platform = platform_map.get(system, "linux")
    else:
        current_platform = platform_map.get(os.name, "linux")

    storage_map = {}
    for storage in storages:
        paths = {
            "windows": storage.get("windows_path"),
            "linux": storage.get("linux_path"),
            "mac": storage.get("mac_path"),
        }
        if paths["windows"] and paths["linux"]:
            for value in paths.values():
                if value:
                    storage_map[value.replace("\\", "/").lower()] = paths[current_platform]

    normalized_path = path.replace("\\", "/").lower()
    for old_prefix, new_prefix in storage_map.items():
        if normalized_path.startswith(old_prefix):
            output = os.path.normpath(new_prefix + path[len(old_prefix):])
            output = output.replace("\\", "/")
            return output

    output = os.path.normpath(path)
    output = output.replace("\\", "/")
    return output


def get_task_context(
    task_id: int, sg: Any = None, *, include_core_session: bool = False,
) -> Optional[Dict[str, Any]]:
    """
    Fetch ShotGrid Task metadata for a specific Task ID.
    """
    user = None
    if not sg:
        sg, user = sgtk_login()

    context = _fetch_entity_context(sg, "Task", task_id)
    if context is not None and include_core_session:
        from .core import open_core_session
        context = dict(context)
        context["core_session"] = open_core_session(context, sg=sg, user=user)
    return context


def get_entity_context(entity_type: str, entity_id: int, sg=None) -> Optional[Dict[str, Any]]:
    """
    Fetch entity metadata for a supported ShotGrid entity type.

    Args:
        entity_type: One of "Task", "Shot", or "Asset".
        entity_id: Entity ID to query.
    """
    if not sg:
        sg, user = sgtk_login()

    return _fetch_entity_context(sg, entity_type, entity_id)


def get_shot_context(shot_id: int, sg=None) -> Optional[Dict[str, Any]]:
    """
    Fetch ShotGrid Shot metadata for a specific Shot ID.
    """

    if not sg:
        sg, user = sgtk_login()

    return _fetch_entity_context(sg, "Shot", shot_id)


def get_asset_context(asset_id: int, sg=None) -> Optional[Dict[str, Any]]:
    """
    Fetch ShotGrid Asset metadata for a specific Asset ID.
    """

    if not sg:
        sg, user = sgtk_login()


    return _fetch_entity_context(sg, "Asset", asset_id)


def get_project_context(project_id: int, sg=None) -> Optional[Dict[str, Any]]:
    """
    Fetch ShotGrid Project metadata for a specific Project ID.
    """
    if not sg:
        sg, user = sgtk_login()

    _require_positive_int(project_id, "project_id")
    row = sg.find_one("Project", [["id", "is", project_id]], _project_fields())
    if not row:
        return None
    if "sg_status" in row:
        row["sg_status"] = _status_name(row.get("sg_status")) or row.get("sg_status")
    return row


def list_active_projects(sg=None) -> List[Dict[str, Any]]:
    """
    Return active, non-template projects with basic metadata.
    """
    if not sg:
        sg, user = sgtk_login()

    filters = [
        ["sg_status", "in", list(ACTIVE_PROJECT_STATUSES)],
        ["is_template", "is", False],
    ]
    rows = sg.find("Project", filters, _project_fields()) or []
    for row in rows:
        if "sg_status" in row:
            row["sg_status"] = _status_name(row.get("sg_status")) or row.get("sg_status")
    return rows


def parse_link(link: str, sg=None) -> Optional[Dict[str, Any]]:
    """
    Resolve entity context from a ShotGrid URL/path.

    Returns:
        dict | None: Entity context for Task, Shot, or Asset.
    """

    if not sg:
        sg, user = sgtk_login()

    entity_type, entity_id = _parse_shotgrid_entity(link)  # assumed to exist
    _require_positive_int(entity_id, "entity_id")

    if entity_type not in {"Task", "Shot", "Asset"}:
        raise ValueError(
            f"{entity_type}:{entity_id} not recognised as Task, Shot, or Asset and cannot be resolved to context"
        )

    return _fetch_entity_context(sg, entity_type, entity_id)


from .publisher import MIN_DESCRIPTION_LENGTH, ShotgunPublish  # noqa: E402
