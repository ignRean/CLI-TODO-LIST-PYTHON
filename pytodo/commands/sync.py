"""Cross-device sync: pairing codes (code, link, unlink, pair) and the cloud sync itself."""

import json
import uuid
import secrets
import re

from .. import runtime
from ..ansi import C_B_CYAN, C_B_GREEN, C_CYAN, C_GRAY, C_GREEN, C_RED, C_RESET, C_WHITE, C_YELLOW
from ..text import sanitize_text
from ..clock import get_local_date_str
from ..storage import (
    get_local_todos,
    get_pairing_code,
    get_tombstones,
    save_local_todos,
    set_pairing_code,
)
from ..timeparse import parse_due_time, parse_duration
from .backup import clean_task_extras

# Task fields synced in the 'meta' column (db/migrations/2026-11-27-task-meta-and-email.sql)
META_KEYS = ("notes", "mit", "focus_sec", "routine_id")


def generate_unique_pairing_code() -> str:
    """Generates a collision-resistant 8-character pairing code excluding ambiguous chars (0/O, 1/I, L)."""
    chars = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
    return "".join(secrets.choice(chars) for _ in range(8))


async def cli_code(args):
    """
    Syntax: code (or link code)
    Displays the active pairing key linked to this dataset.
    """
    code = get_pairing_code()
    if not code:
        return (
            f"{C_GRAY}[○] Device is not linked to any cloud pairing key.{C_RESET}\n"
            f"{C_WHITE}Run {C_CYAN}'link generate'{C_WHITE} to create a unique 8-character cross-device key.{C_RESET}"
        )
    return (
        f"{C_GREEN}[●] Active Pairing Key:{C_RESET} {C_B_CYAN}{code}{C_RESET}\n"
        f"{C_GRAY}Run {C_WHITE}'link {code}'{C_GRAY} on your phone or laptop to sync instantly without passwords.{C_RESET}"
    )


async def cli_link(args):
    """
    Syntax: link [generate | <code> | code | status | unlink | reset]
    Frictionless 8-character Base32 cross-device pairing without email/passwords.
    """
    subcmd = args[0].lower() if args else "status"
    
    if subcmd in ("generate", "new"):
        existing_code = get_pairing_code()
        has_force = any(a.lower() in ("--force", "-f", "--confirm", "-y") for a in args[1:])
        if existing_code and not has_force:
            return (
                f"{C_YELLOW}[!] Warning: This device is already linked to pairing key {C_CYAN}{existing_code}{C_YELLOW}.{C_RESET}\n"
                f"{C_WHITE}Generating a new key will unpair this device from {C_CYAN}{existing_code}{C_WHITE} and register a new dataset key.\n"
                f"Other devices using {C_CYAN}{existing_code}{C_WHITE} will no longer sync with this device.\n"
                f"Your local tasks will be PRESERVED and re-keyed to the new code.\n\n"
                f"To confirm, run: {C_B_CYAN}link generate --force{C_RESET}"
            )

        # Atomic unique insertion loop into Supabase (up to 5 retries on collision)
        code = None
        for _ in range(5):
            candidate = generate_unique_pairing_code()
            if hasattr(runtime.window, "PyTodoBridge") and hasattr(runtime.window.PyTodoBridge, "supabaseInsertAccount"):
                try:
                    raw = await runtime.window.PyTodoBridge.supabaseInsertAccount(candidate)
                    res = json.loads(str(raw)) if raw else {}
                    if res.get("error"):
                        continue
                    code = candidate
                    break
                except Exception:
                    continue
            else:
                code = candidate
                break

        if not code:
            code = generate_unique_pairing_code()

        set_pairing_code(code)
        
        # Update existing local tasks with this pairing code
        todos = get_local_todos()
        for t in todos:
            t["pairing_code"] = code
            t["synced"] = False
        save_local_todos(todos)
        
        try:
            runtime.window.PyTodoBridge.setPairingCode(code)
            runtime.window.PyTodoBridge.triggerBackgroundSync()
        except Exception:
            pass
            
        return (
            f"{C_B_GREEN}[✔] Pairing key generated:{C_RESET} {C_B_CYAN}{code}{C_RESET}\n"
            f"{C_GRAY}Run {C_WHITE}'link {code}'{C_GRAY} on your other phone/laptop to sync instantly without passwords.{C_RESET}"
        )

    elif subcmd in ("code", "get"):
        return await cli_code(args[1:])
        
    elif subcmd == "unlink":
        set_pairing_code("")
        try:
            runtime.window.PyTodoBridge.setPairingCode("")
        except Exception:
            pass
        return f"{C_YELLOW}[!] Device unlinked. Tasks will remain local-only.{C_RESET}"

    elif subcmd in ("reset", "wipe"):
        has_force = any(a.lower() in ("--force", "-f", "--confirm", "-y") for a in args[1:])
        if not has_force:
            return (
                f"{C_RED}[CAUTION] This will permanently wipe all local tasks and generate a fresh key.{C_RESET}\n"
                f"To confirm, run: {C_B_CYAN}link reset --force{C_RESET}"
            )
        save_local_todos([])
        set_pairing_code("")
        return await cli_link(["generate", "--force"])
        
    elif subcmd == "status":
        code = get_pairing_code()
        if code:
            return f"{C_GREEN}[●] Linked to Pairing Key:{C_RESET} {C_CYAN}{code}{C_RESET}\n{C_GRAY}Type 'sync' to force cloud push/pull, or 'code' to share.{C_RESET}"
        return f"{C_GRAY}[○] Not linked to any device. Type 'link generate' or 'link <code>' to pair.{C_RESET}"
        
    else:
        # User provided a pairing code, e.g. 'link 7K9M2P' or 'link 849201'
        code = subcmd.strip().upper()
        if not re.match(r'^[A-Z0-9]{6,8}$', code):
            return f"{C_RED}Error: Pairing key must be a 6 to 8 character alphanumeric code (e.g. 'link 7K9M2P' or 'link 849201').{C_RESET}"
            
        # Pre-flight check against todo_accounts
        if hasattr(runtime.window, "PyTodoBridge") and hasattr(runtime.window.PyTodoBridge, "supabaseCheckAccount"):
            try:
                raw = await runtime.window.PyTodoBridge.supabaseCheckAccount(code)
                res = json.loads(str(raw)) if raw else {}
                if not res.get("error"):
                    rows = res.get("data") or []
                    if len(rows) == 0:
                        return f"{C_RED}Error: Pairing key '{code}' not found on server. Check the key or run 'link generate' on the primary device first.{C_RESET}"
            except Exception:
                pass

        set_pairing_code(code)
        try:
            runtime.window.PyTodoBridge.setPairingCode(code)
        except Exception:
            pass

        # This device's tasks join the new key: upload them instead of treating them as
        # synced (sync would otherwise read "not on the server" as "deleted elsewhere").
        todos = get_local_todos()
        if todos:
            for t in todos:
                if t.get("pairing_code") != code:
                    t["pairing_code"] = code
                    t["synced"] = False
            save_local_todos(todos)

        # Immediate pull and merge
        sync_res = await cli_sync([])
        return f"{C_GREEN}[✔] Successfully linked to key {C_CYAN}{code}{C_RESET}.\n{sync_res}"


async def cli_unlink(args):
    """Shortcut alias to unlink the device."""
    return await cli_link(["unlink"] + args)


async def cli_sync(args):
    """
    Syntax: sync
    Executes batched cloud push and element-level Last-Write-Wins (LWW) pull with tombstone deletion.
    """
    pairing_code = get_pairing_code()
    if not pairing_code:
        return f"{C_YELLOW}[!] Not linked to any cloud pairing key. Run 'link generate' first.{C_RESET}"
        
    todos = get_local_todos()
    today_date = get_local_date_str()
    tombstones = get_tombstones()
    
    try:
        runtime.window.PyTodoBridge.setSyncStatus("SYNCING")
    except Exception:
        pass
        
    try:
        # 1. Process and Delete Local Tombstones from Supabase
        if tombstones:
            if hasattr(runtime.window, "PyTodoBridge") and hasattr(runtime.window.PyTodoBridge, "supabaseDeleteTombstones"):
                try:
                    await runtime.window.PyTodoBridge.supabaseDeleteTombstones(pairing_code, json.dumps(tombstones))
                except Exception:
                    pass

        # 2. Pull Remote Records for pairing_code & today (filtering out tombstones)
        remote_rows = []
        fetched = False  # True only when the server really answered with its list of tasks
        if hasattr(runtime.window, "PyTodoBridge") and hasattr(runtime.window.PyTodoBridge, "supabaseFetchTodos"):
            raw = await runtime.window.PyTodoBridge.supabaseFetchTodos(pairing_code, today_date)
            res = json.loads(str(raw)) if raw else {}
            if res.get("error"):
                raise Exception(res["error"])
            fetched = isinstance(res.get("data"), list)
            remote_rows = res.get("data") or []

        if tombstones:
            t_set = set(tombstones)
            remote_rows = [r for r in remote_rows if str(r["id"]) not in t_set]

        # 3. Element-Level Last-Write-Wins (LWW) Merge with Remote Sanitization
        def norm_ts(ts):
            return str(ts or "").replace("Z", "+00:00")

        def sanitize_remote_subtasks(subs, parent_display_id):
            if not isinstance(subs, list):
                return []
            clean = []
            for idx, s in enumerate(subs):
                if isinstance(s, dict):
                    item = {
                        "id": str(s.get("id") or f"{parent_display_id}.{idx + 1}"),
                        "uuid": s.get("uuid"),
                        "title": sanitize_text(s.get("title", "")),
                        "done": bool(s.get("done", False)),
                        "updated_at": norm_ts(s.get("updated_at"))
                    }
                    # Optional fields are only set when the sender included them, so a
                    # subtask from an older client doesn't wipe a deadline kept here.
                    if "due_time" in s:
                        item["due_time"] = parse_due_time(str(s["due_time"])) if s.get("due_time") else None
                    if "duration_minutes" in s:
                        item["duration_minutes"] = parse_duration(str(s["duration_minutes"])) if s.get("duration_minutes") else None
                    if isinstance(s.get("focus_sec"), int) and s["focus_sec"] > 0:
                        item["focus_sec"] = s["focus_sec"]
                    if s.get("created_at"):
                        item["created_at"] = norm_ts(s.get("created_at"))
                    clean.append(item)
            return clean

        def merge_subtasks_lww(loc_subs, rem_subs, parent_disp_id):
            merged = []
            rem_used = set()

            for s_loc in loc_subs:
                loc_uuid = s_loc.get("uuid")
                loc_id = str(s_loc.get("id", "")).strip()
                loc_sub_idx = loc_id.split(".", 1)[1] if "." in loc_id else loc_id
                loc_title = s_loc.get("title", "").strip().lower()

                match_idx = None
                for i, s_rem in enumerate(rem_subs):
                    if i in rem_used:
                        continue
                    rem_uuid = s_rem.get("uuid")
                    rem_id = str(s_rem.get("id", "")).strip()
                    rem_sub_idx = rem_id.split(".", 1)[1] if "." in rem_id else rem_id
                    rem_title = s_rem.get("title", "").strip().lower()

                    if loc_uuid and rem_uuid and loc_uuid == rem_uuid:
                        match_idx = i
                        break
                    if loc_id and rem_id and (loc_id == rem_id or (loc_sub_idx and loc_sub_idx == rem_sub_idx)):
                        match_idx = i
                        break
                    if loc_title and rem_title and loc_title == rem_title:
                        match_idx = i
                        break

                if match_idx is not None:
                    rem_used.add(match_idx)
                    s_rem = rem_subs[match_idx]
                    loc_ts = norm_ts(s_loc.get("updated_at"))
                    rem_ts = norm_ts(s_rem.get("updated_at"))
                    chosen = s_rem if rem_ts > loc_ts else s_loc
                    # Start from the local copy so fields the merge doesn't decide
                    # (deadline, estimate, focus time) aren't dropped.
                    merged_sub = dict(s_loc)
                    merged_sub.update({
                        "id": s_loc.get("id") or s_rem.get("id") or "",
                        "uuid": s_loc.get("uuid") or s_rem.get("uuid") or str(uuid.uuid4()),
                        "title": chosen.get("title", ""),
                        "done": bool(chosen.get("done")),
                        "updated_at": max(loc_ts, rem_ts)
                    })
                    for key in ("due_time", "duration_minutes"):
                        if key in chosen:
                            merged_sub[key] = chosen[key]
                    merged_sub["focus_sec"] = max(int(s_loc.get("focus_sec") or 0), int(s_rem.get("focus_sec") or 0))
                    if not merged_sub["focus_sec"]:
                        merged_sub.pop("focus_sec")
                    merged.append(merged_sub)
                else:
                    merged.append(s_loc)

            for i, s_rem in enumerate(rem_subs):
                if i not in rem_used:
                    merged.append(s_rem)

            existing_sub_indices = []
            for s in merged:
                cur_id = str(s.get("id", "")).strip()
                if "." in cur_id:
                    try:
                        existing_sub_indices.append(int(cur_id.split(".", 1)[1]))
                    except ValueError:
                        pass
            next_idx = max(existing_sub_indices, default=0) + 1
            for s in merged:
                if not s.get("id") or not str(s["id"]).startswith(f"{parent_disp_id}."):
                    s["id"] = f"{parent_disp_id}.{next_idx}"
                    next_idx += 1
                if not s.get("uuid"):
                    s["uuid"] = str(uuid.uuid4())
            return merged

        local_map_by_uuid = {t.get("uuid") or t["id"]: t for t in todos}
        local_map_by_id = {t["id"]: t for t in todos}
        existing_numeric_ids = [int(t["id"]) for t in todos if str(t.get("id", "")).isdigit()]
        next_num_id = max(existing_numeric_ids, default=0) + 1

        for r in remote_rows:
            rid = str(r["id"])
            clean_title = sanitize_text(r.get("title", ""))
            r_updated = norm_ts(r.get("updated_at"))

            loc = local_map_by_uuid.get(rid) or local_map_by_id.get(rid)
            if not loc:
                disp_id = str(next_num_id)
                next_num_id += 1
                clean_subs = sanitize_remote_subtasks(r.get("subtasks"), disp_id)
                new_item = {
                    "id": disp_id,
                    "uuid": rid,
                    "pairing_code": pairing_code,
                    "task_date": str(r.get("task_date") or today_date),
                    "title": clean_title,
                    "due_time": r.get("due_time"),
                    "duration_minutes": r.get("duration_minutes"),
                    "done": bool(r.get("done", False)),
                    "subtasks": clean_subs,
                    "created_at": norm_ts(r.get("created_at") or r_updated),
                    "updated_at": r_updated,
                    "synced": True
                }
                if isinstance(r.get("meta"), dict):
                    new_item.update(clean_task_extras(r["meta"]))
                todos.append(new_item)
                local_map_by_uuid[rid] = new_item
                local_map_by_id[disp_id] = new_item
            else:
                loc_updated = norm_ts(loc.get("updated_at"))
                clean_subs = sanitize_remote_subtasks(r.get("subtasks"), loc["id"])
                merged_subs = merge_subtasks_lww(loc.get("subtasks", []), clean_subs, loc["id"])
                loc["subtasks"] = merged_subs

                if r_updated > loc_updated:
                    loc["title"] = clean_title
                    loc["due_time"] = r.get("due_time")
                    loc["duration_minutes"] = r.get("duration_minutes")
                    if isinstance(r.get("meta"), dict):  # servers without the meta column send none
                        for key in META_KEYS:
                            loc.pop(key, None)
                        loc.update(clean_task_extras(r["meta"]))
                    if merged_subs and all(s.get("done") for s in merged_subs):
                        loc["done"] = True
                    else:
                        loc["done"] = bool(r.get("done", False))
                    loc["updated_at"] = r_updated
                    loc["synced"] = True
                else:
                    if merged_subs and all(s.get("done") for s in merged_subs):
                        loc["done"] = True
                    if loc_updated > r_updated:
                        loc["synced"] = False
                    else:
                        loc["synced"] = True

        # 3b. Deleted on another device: a task this device has synced before (and hasn't
        # changed since) that the server no longer has was deleted elsewhere, so drop it here
        # too. Only after a real fetch; unsynced local edits always win and get pushed again.
        removed_keys = set()
        if fetched:
            remote_ids = {str(r["id"]) for r in remote_rows}
            kept = []
            for t in todos:
                key = str(t.get("uuid") or t["id"])
                if (t.get("synced") and key not in remote_ids
                        and str(t.get("task_date") or today_date) >= today_date
                        and (t.get("pairing_code") or pairing_code) == pairing_code):
                    removed_keys.add(key)
                    continue
                kept.append(t)
            todos = kept

        # Concurrency safety: Re-read local storage to avoid discarding in-flight additions and in-flight edits
        fresh_local = get_local_todos()
        fresh_map = {f.get("uuid") or f["id"]: f for f in fresh_local}
        current_keys = {t.get("uuid") or t["id"] for t in todos}
        tombstone_set = set(tombstones) if tombstones else set()

        for f_key, f_task in fresh_map.items():
            if f_key in tombstone_set:
                continue
            if str(f_key) in removed_keys and f_task.get("synced"):
                continue
            if f_key not in current_keys:
                todos.append(f_task)
                current_keys.add(f_key)
            else:
                for idx, t in enumerate(todos):
                    t_key = t.get("uuid") or t["id"]
                    if t_key == f_key:
                        if norm_ts(f_task.get("updated_at")) > norm_ts(t.get("updated_at")):
                            todos[idx] = f_task
                        break

        # 4. Batched Push of Dirty Records (with merged subtasks)
        dirty = [t for t in todos if not t.get("synced")]
        if dirty:
            batch_payload = []
            for item in dirty:
                batch_payload.append({
                    "id": item.get("uuid") or item["id"],
                    "pairing_code": pairing_code,
                    "task_date": item.get("task_date") or today_date,
                    "title": item["title"],
                    "due_time": item.get("due_time"),
                    "duration_minutes": item.get("duration_minutes"),
                    "done": item.get("done", False),
                    "subtasks": item.get("subtasks", []),
                    "updated_at": item["updated_at"],
                    # notes, top-3 rank, focus time, routine (ignored by servers without
                    # the v2.8 migration; always sent so clearing notes reaches other devices)
                    "meta": clean_task_extras(item)
                })
            if hasattr(runtime.window, "PyTodoBridge") and hasattr(runtime.window.PyTodoBridge, "supabaseUpsertTodos"):
                raw = await runtime.window.PyTodoBridge.supabaseUpsertTodos(json.dumps(batch_payload))
                res = json.loads(str(raw)) if raw else {}
                if res.get("error"):
                    raise Exception(res["error"])
                for item in dirty:
                    item["synced"] = True
                    item["pairing_code"] = pairing_code

        merged_todos = todos
        save_local_todos(merged_todos)

        try:
            runtime.window.PyTodoBridge.setSyncStatus("SYNCED")
        except Exception:
            pass

        gone = f", {len(removed_keys)} deleted on another device" if removed_keys else ""
        return f"{C_GREEN}[✔] Cloud synchronization complete.{C_RESET} ({len(merged_todos)} tasks synced{gone})"
    except Exception as err:
        try:
            runtime.window.PyTodoBridge.setSyncStatus("OFFLINE")
        except Exception:
            pass
        return f"{C_YELLOW}[!] Cloud sync paused (offline or network error): {str(err)}{C_RESET}"


async def cli_pair(args):
    """
    Syntax: pair [status | new | generate | link <code> | unlink | sync]
    Unified pairing helper matching user intuition.
    """
    if not args:
        return await cli_code([])
    sub = args[0].lower()
    if sub in ("status", "info"):
        return await cli_link(["status"])
    if sub in ("new", "generate", "create"):
        return await cli_link(["generate"] + args[1:])
    if sub == "sync":
        return await cli_sync(args[1:])
    if sub == "unlink":
        return await cli_unlink([])
    if sub == "link" and len(args) > 1:
        return await cli_link(args[1:])
    return await cli_link(args)
