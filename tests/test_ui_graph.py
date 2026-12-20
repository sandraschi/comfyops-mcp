"""Canvas (UI) workflow -> API prompt conversion."""

from __future__ import annotations

from comfyops_mcp.ui_graph import canvas_to_api

INFO = {
    "Loader": {"input": {"required": {"ckpt_name": [["a.safetensors", "b.safetensors"], {}]}}, "output": ["MODEL"]},
    "Sampler": {
        "input": {
            "required": {
                "model": ["MODEL", {}],
                "seed": ["INT", {"default": 0, "control_after_generate": True}],
                "steps": ["INT", {"default": 20}],
                "sampler_name": [["euler", "ddim"], {}],
                "denoise": ["FLOAT", {"default": 1.0}],
            }
        },
        "output": ["LATENT"],
    },
    "Patch": {"input": {"required": {"model": ["MODEL", {}], "strength": ["FLOAT", {}]}}, "output": ["MODEL"]},
    "Save": {"input": {"required": {"latent": ["LATENT", {}], "prefix": ["STRING", {}]}}, "output": []},
    "Text": {"input": {"required": {"text": ["STRING", {}]}}, "output": ["STRING"]},
    "Remesh": {
        "input": {
            "required": {
                "resolution": ["INT", {"default": 512}],
                "mode": [
                    "COMFY_DYNAMICCOMBO_V3",
                    {
                        "options": [
                            {"key": "udf", "inputs": {"required": {"qef": ["BOOLEAN", {"default": False}]}}},
                            {"key": "solid", "inputs": {"required": {"band": ["FLOAT", {"default": 1.0}]}}},
                        ]
                    },
                ],
                "faces": ["INT", {"default": 1000}],
            }
        },
        "output": ["MESH"],
    },
    "Boxes": {"input": {"required": {"points": ["POINTLIST", {}], "color": ["COLOR", {"default": "#fff"}]}}},
}


def node(node_id, kind, values=None, inputs=None, mode=0, outputs=None):
    return {
        "id": node_id,
        "type": kind,
        "mode": mode,
        "widgets_values": values or [],
        "inputs": inputs or [],
        "outputs": outputs or [],
    }


def sock(name, kind, link=None, widget=False):
    out = {"name": name, "type": kind, "link": link}
    if widget:
        out["widget"] = {"name": name}
    return out


def test_widgets_are_named_and_seed_control_is_dropped():
    wf = {
        "nodes": [
            node(1, "Loader", ["b.safetensors"]),
            node(2, "Sampler", [42, "randomize", 30, "ddim", 0.5], [sock("model", "MODEL", 10)]),
        ],
        "links": [[10, 1, 0, 2, 0, "MODEL"]],
    }
    api = canvas_to_api(wf, INFO)
    assert api["1"] == {"class_type": "Loader", "inputs": {"ckpt_name": "b.safetensors"}}
    assert api["2"]["inputs"] == {
        "model": ["1", 0],
        "seed": 42,
        "steps": 30,
        "sampler_name": "ddim",
        "denoise": 0.5,
    }


def test_missing_trailing_widgets_take_the_default():
    wf = {"nodes": [node(2, "Sampler", [7, "fixed"], [sock("model", "MODEL")])], "links": []}
    inputs = canvas_to_api(wf, INFO)["2"]["inputs"]
    assert inputs["seed"] == 7
    assert inputs["steps"] == 20
    assert inputs["denoise"] == 1.0
    assert "model" not in inputs


def test_notes_are_dropped_and_muted_nodes_cut_the_link():
    wf = {
        "nodes": [
            node(1, "Loader", ["a.safetensors"], mode=2),
            node(2, "Sampler", [1, "fixed", 20, "euler", 1.0], [sock("model", "MODEL", 10)]),
            node(3, "MarkdownNote", ["hello"]),
        ],
        "links": [[10, 1, 0, 2, 0, "MODEL"]],
    }
    api = canvas_to_api(wf, INFO)
    assert set(api) == {"2"}
    assert "model" not in api["2"]["inputs"]


def test_bypassed_node_passes_its_same_typed_input_through():
    wf = {
        "nodes": [
            node(1, "Loader", ["a.safetensors"]),
            node(5, "Patch", [0.8], [sock("model", "MODEL", 10)], mode=4, outputs=[{"type": "MODEL"}]),
            node(2, "Sampler", [1, "fixed", 20, "euler", 1.0], [sock("model", "MODEL", 11)]),
        ],
        "links": [[10, 1, 0, 5, 0, "MODEL"], [11, 5, 0, 2, 0, "MODEL"]],
    }
    api = canvas_to_api(wf, INFO)
    assert "5" not in api
    assert api["2"]["inputs"]["model"] == ["1", 0]


def test_reroute_and_legacy_primitive_are_resolved_away():
    wf = {
        "nodes": [
            node(1, "Loader", ["a.safetensors"]),
            node(6, "Reroute", inputs=[sock("", "*", 10)]),
            node(7, "PrimitiveNode", [99, "fixed"]),
            node(
                2,
                "Sampler",
                [1, "fixed", 20, "euler", 1.0],
                [sock("model", "MODEL", 11), sock("seed", "INT", 12, widget=True)],
            ),
        ],
        "links": [[10, 1, 0, 6, 0, "MODEL"], [11, 6, 0, 2, 0, "MODEL"], [12, 7, 0, 2, 1, "INT"]],
    }
    api = canvas_to_api(wf, INFO)
    assert set(api) == {"1", "2"}
    assert api["2"]["inputs"]["model"] == ["1", 0]
    assert api["2"]["inputs"]["seed"] == 99


def test_dynamic_combo_takes_its_sub_inputs_in_order():
    wf = {"nodes": [node(1, "Remesh", [768, "solid", 2.5, 5000])], "links": []}
    assert canvas_to_api(wf, INFO)["1"]["inputs"] == {
        "resolution": 768,
        "mode": "solid",
        "mode.band": 2.5,
        "faces": 5000,
    }


def test_custom_widget_types_and_list_values():
    wf = {"nodes": [node(1, "Boxes", [[1, 2], "#000"])], "links": []}
    inputs = canvas_to_api(wf, INFO)["1"]["inputs"]
    # A bare two-item list would be read by ComfyUI as a link.
    assert inputs == {"points": {"__value__": [1, 2]}, "color": "#000"}


def _subgraph_workflow(instance_inputs, instance_mode=0, instance_values=None, proxies=None):
    sub = {
        "id": "sub-1",
        "inputs": [
            {"name": "text", "type": "STRING", "linkIds": [3]},
            {"name": "steps", "type": "INT", "linkIds": [4]},
        ],
        "outputs": [{"name": "LATENT", "type": "LATENT", "linkIds": [2]}],
        "nodes": [
            node(1, "Loader", ["a.safetensors"]),
            node(
                2,
                "Sampler",
                [5, "fixed", 12, "euler", 1.0],
                [sock("model", "MODEL", 1), sock("steps", "INT", 4, widget=True)],
            ),
            node(3, "Text", ["inner"], [sock("text", "STRING", 3, widget=True)]),
        ],
        "links": [
            {"id": 1, "origin_id": 1, "origin_slot": 0, "target_id": 2, "target_slot": 0},
            {"id": 2, "origin_id": 2, "origin_slot": 0, "target_id": -20, "target_slot": 0},
            {"id": 3, "origin_id": -10, "origin_slot": 0, "target_id": 3, "target_slot": 0},
            {"id": 4, "origin_id": -10, "origin_slot": 1, "target_id": 2, "target_slot": 1},
        ],
    }
    instance = node(50, "sub-1", instance_values, instance_inputs, mode=instance_mode)
    instance["properties"] = {"proxyWidgets": proxies or []}
    return {
        "nodes": [
            node(40, "Text", ["outer prompt"]),
            instance,
            node(60, "Save", ["out"], [sock("latent", "LATENT", 21)]),
        ],
        "links": [[20, 40, 0, 50, 0, "STRING"], [21, 50, 0, 60, 0, "LATENT"]],
        "definitions": {"subgraphs": [sub]},
    }


def test_subgraph_is_flattened_with_prefixed_ids():
    api = canvas_to_api(_subgraph_workflow([sock("text", "STRING", 20, widget=True)]), INFO)
    assert set(api) == {"40", "50:1", "50:2", "50:3", "60"}
    assert api["50:2"]["inputs"]["model"] == ["50:1", 0]
    assert api["50:3"]["inputs"]["text"] == ["40", 0]
    assert api["60"]["inputs"]["latent"] == ["50:2", 0]


def test_unlinked_subgraph_input_keeps_the_inner_widget_value():
    api = canvas_to_api(_subgraph_workflow([sock("text", "STRING", 20, widget=True)]), INFO)
    assert api["50:2"]["inputs"]["steps"] == 12


def test_value_stored_on_the_instance_wins_over_the_inner_widget():
    wf = _subgraph_workflow(
        [sock("text", "STRING", 20, widget=True)], instance_values=[None, 33], proxies=[["-1", "text"], ["-1", "steps"]]
    )
    assert canvas_to_api(wf, INFO)["50:2"]["inputs"]["steps"] == 33


def test_bypassed_subgraph_instance_emits_nothing():
    api = canvas_to_api(_subgraph_workflow([sock("text", "STRING", 20)], instance_mode=4), INFO)
    assert set(api) == {"40", "60"}
    assert "latent" not in api["60"]["inputs"]
