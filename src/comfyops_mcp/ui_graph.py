"""Convert a ComfyUI canvas (UI) workflow into the API prompt format.

ComfyUI does this in its browser frontend only; the server accepts API format.
Official templates are canvas files, a third of them with nested subgraphs, so
running them headless needs the same conversion here:

- subgraph instances are flattened; inner node ids become "<instance>:<inner>"
- bypassed nodes (mode 4) pass a same-typed input through, muted ones (mode 2) cut the link
- Reroute and PrimitiveNode are resolved away
- widgets_values are mapped to input names using /object_info
"""

from __future__ import annotations

from typing import Any

MUTED, BYPASSED = 2, 4
SUBGRAPH_INPUT, SUBGRAPH_OUTPUT = -10, -20
_WIDGET_TYPES = {"INT", "FLOAT", "STRING", "BOOLEAN", "COMBO"}
_SEED_CONTROL = {"fixed", "increment", "decrement", "randomize"}
_NOTES = {"Note", "MarkdownNote"}
_DYNAMIC_COMBO = "COMFY_DYNAMICCOMBO_V3"


class _Graph:
    """One graph level: the root canvas or one subgraph instance."""

    def __init__(self, data: dict, prefix: str = "", parent: _Graph | None = None, instance: dict | None = None):
        self.prefix = prefix
        self.parent = parent
        self.instance = instance
        self.data = data
        self.nodes = {n["id"]: n for n in data.get("nodes") or [] if isinstance(n, dict) and "id" in n}
        # link id -> (origin node, origin slot, target node, target slot)
        self.links: dict[int, tuple[Any, int, Any, int]] = {}
        for link in data.get("links") or []:
            if isinstance(link, dict):
                self.links[link["id"]] = (
                    link["origin_id"],
                    link["origin_slot"],
                    link.get("target_id"),
                    link.get("target_slot"),
                )
            elif isinstance(link, (list, tuple)) and len(link) >= 5:
                self.links[link[0]] = (link[1], link[2], link[3], link[4])


def _is_widget(kind: Any, opts: dict, socket_types: set[str]) -> bool:
    if opts.get("forceInput"):
        return False
    if isinstance(kind, list) or kind in _WIDGET_TYPES or kind == _DYNAMIC_COMBO or opts.get("socketless"):
        return True
    if isinstance(kind, str) and "," in kind:
        return all(part.strip() in _WIDGET_TYPES for part in kind.split(","))
    # Custom widget types (COLOR, LOAD_3D, ...) are never produced by a node output.
    return (
        isinstance(kind, str)
        and kind not in socket_types
        and kind != "*"
        and "," not in kind
        and not kind.startswith("COMFY_")
    )


def _assign_widgets(
    inputs: dict, values: list, pos: int, sockets: set[str], socket_types: set[str], out: dict, prefix: str = ""
) -> int:
    """Hand widgets_values out to the inputs that own them, in the order the canvas stores them."""
    for group in ("required", "optional"):
        for name, meta in (inputs.get(group) or {}).items():
            if not isinstance(meta, (list, tuple)) or not meta:
                continue
            kind = meta[0]
            opts = meta[1] if len(meta) > 1 and isinstance(meta[1], dict) else {}
            full = prefix + name
            if full in sockets or not _is_widget(kind, opts, socket_types):
                continue
            options = opts.get("options") or []
            if pos < len(values):
                value = values[pos]
                pos += 1
                # A bare list in API format means a link; a list value has to be wrapped.
                out[full] = {"__value__": value} if isinstance(value, list) else value
            else:
                # Older saved files lack widgets added later; the canvas fills in the default.
                value = opts.get("default")
                if value is None and kind == _DYNAMIC_COMBO and options:
                    value = options[0].get("key")
                if value is None and group == "required" and opts.get("socketless"):
                    value = {}
                if value is not None and group == "required":
                    out[full] = value
            if kind == "INT" and pos < len(values) and isinstance(values[pos], str) and values[pos] in _SEED_CONTROL:
                pos += 1  # "control after generate" lives in the canvas only, it is not a node input
            if kind == _DYNAMIC_COMBO:
                chosen = next((o for o in options if isinstance(o, dict) and o.get("key") == value), None)
                if chosen:
                    pos = _assign_widgets(
                        chosen.get("inputs") or {}, values, pos, sockets, socket_types, out, f"{full}."
                    )
    return pos


def _widget_values(node: dict, spec: dict, socket_types: set[str]) -> dict[str, Any]:
    values = node.get("widgets_values")
    if isinstance(values, dict):
        return dict(values)
    sockets = {i.get("name") for i in node.get("inputs") or [] if "widget" not in i}
    out: dict[str, Any] = {}
    _assign_widgets(spec.get("input") or {}, list(values or []), 0, sockets, socket_types, out)
    return out


class _Converter:
    def __init__(self, workflow: dict, object_info: dict):
        self.object_info = object_info
        self.socket_types = {
            t for spec in object_info.values() for t in (spec.get("output") or []) if isinstance(t, str)
        }
        subs = (workflow.get("definitions") or {}).get("subgraphs") or []
        self.subgraphs = {s["id"]: s for s in subs if isinstance(s, dict) and "id" in s}
        self.api: dict[str, dict] = {}
        self._emit(_Graph(workflow))

    def _child(self, graph: _Graph, node: dict) -> _Graph:
        return _Graph(self.subgraphs[node["type"]], f"{graph.prefix}{node['id']}:", graph, node)

    def _resolve(self, graph: _Graph, link_id: Any, depth: int = 0) -> tuple[str, Any] | None:
        """Follow a link to what really feeds it: ("link", [id, slot]), ("value", v) or None."""
        if link_id is None or link_id not in graph.links or depth > 200:
            return None
        origin_id, slot = graph.links[link_id][:2]

        if origin_id == SUBGRAPH_INPUT:
            if graph.parent is None or graph.instance is None:
                return None
            slots = graph.data.get("inputs") or []
            if slot >= len(slots):
                return None
            name = slots[slot].get("name")
            for inp in graph.instance.get("inputs") or []:
                if inp.get("name") == name and inp.get("link") is not None:
                    return self._resolve(graph.parent, inp["link"], depth + 1)
            return self._promoted_value(graph, slot, name)

        node = graph.nodes.get(origin_id)
        if node is None or node.get("mode") == MUTED:
            return None
        kind = node.get("type")
        inputs = node.get("inputs") or []

        if node.get("mode") == BYPASSED:
            outputs = node.get("outputs") or []
            want = outputs[slot].get("type") if slot < len(outputs) else None
            same = [i for i in inputs if i.get("type") == want]
            if slot < len(inputs) and inputs[slot].get("type") == want:
                same.insert(0, inputs[slot])
            return self._resolve(graph, same[0].get("link"), depth + 1) if same else None

        if kind == "Reroute":
            return self._resolve(graph, inputs[0].get("link"), depth + 1) if inputs else None

        if kind == "PrimitiveNode":
            values = node.get("widgets_values") or []
            return ("value", values[0]) if values else None

        if kind in self.subgraphs:
            child = self._child(graph, node)
            outs = child.data.get("outputs") or []
            link_ids = outs[slot].get("linkIds") if slot < len(outs) else None
            return self._resolve(child, link_ids[0], depth + 1) if link_ids else None

        return ("link", [f"{graph.prefix}{origin_id}", slot])

    def _promoted_value(self, graph: _Graph, slot: int, name: str) -> tuple[str, Any] | None:
        """Value of a subgraph input that nothing outside is linked to.

        Such an input is a widget promoted onto the instance. Its value is stored on
        the instance, or else it is still the value of the inner widget it drives.
        """
        proxies = (graph.instance.get("properties") or {}).get("proxyWidgets") or []
        stored = graph.instance.get("widgets_values")
        if isinstance(stored, list):
            for idx, proxy in enumerate(proxies):
                if list(proxy) == ["-1", name] and idx < len(stored) and stored[idx] is not None:
                    return ("value", stored[idx])
        for origin_id, origin_slot, target_id, target_slot in graph.links.values():
            if origin_id != SUBGRAPH_INPUT or origin_slot != slot:
                continue
            target = graph.nodes.get(target_id)
            spec = self.object_info.get(target.get("type")) if target else None
            inputs = (target.get("inputs") or []) if target else []
            if not spec or target_slot is None or target_slot >= len(inputs):
                continue
            values = _widget_values(target, spec, self.socket_types)
            input_name = inputs[target_slot].get("name")
            if input_name in values:
                return ("value", values[input_name])
        return None

    def _emit(self, graph: _Graph) -> None:
        for node in graph.nodes.values():
            kind = node.get("type")
            if node.get("mode") in (MUTED, BYPASSED) or not kind:
                continue
            if kind in self.subgraphs:
                self._emit(self._child(graph, node))
                continue
            if kind in ("Reroute", "PrimitiveNode") or kind in _NOTES:
                continue
            spec = self.object_info.get(kind)
            inputs: dict[str, Any] = _widget_values(node, spec, self.socket_types) if spec else {}
            for inp in node.get("inputs") or []:
                name = inp.get("name")
                if not name or inp.get("link") is None:
                    continue
                found = self._resolve(graph, inp["link"])
                if found is not None:
                    inputs[name] = found[1]
                elif "widget" not in inp:
                    inputs.pop(name, None)
            emitted = {"class_type": kind, "inputs": inputs}
            if node.get("title"):
                # Templates label their knobs here ("Float (Duration)", "Width").
                emitted["_meta"] = {"title": str(node["title"])}
            self.api[f"{graph.prefix}{node['id']}"] = emitted


def canvas_to_api(workflow: dict[str, Any], object_info: dict[str, Any] | None) -> dict[str, dict]:
    """Canvas workflow -> API prompt. Without object_info only links convert, not widget values."""
    return _Converter(workflow, object_info or {}).api
