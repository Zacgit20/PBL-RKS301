import json
import os
import shutil
import subprocess

import pytest


SCRIPT_JS_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "../../app/static/script.js")
)


def _find_node_binary():
    node_bin = shutil.which("node") or shutil.which("node.exe")
    if not node_bin:
        pytest.skip("Node.js runtime tidak tersedia untuk mengeksekusi unit test JS.")
    return node_bin


def _run_payment_review_js_harness(scenario_config):
    """Jalankan script.js asli di Node vm dengan mock DOM terisolasi untuk handler a[data-payment-review]."""
    with open(SCRIPT_JS_PATH, "r", encoding="utf-8") as fh:
        script_source = fh.read()

    harness_js = r"""
const fs = require("fs");
const vm = require("vm");

const payload = JSON.parse(fs.readFileSync(0, "utf8"));
const { scriptSource, config } = payload;

const listeners = {};
const fetchCalls = [];
const assignCalls = [];
const replaceStateCalls = [];
const replaceChildrenCalls = [];

function createClassList(initialClasses) {
    const set = new Set(initialClasses || []);
    return {
        add(cls) { set.add(cls); },
        remove(cls) { set.delete(cls); },
        toggle(cls, force) {
            if (force === undefined) {
                if (set.has(cls)) { set.delete(cls); return false; }
                set.add(cls); return true;
            }
            if (force) { set.add(cls); return true; }
            set.delete(cls); return false;
        },
        contains(cls) { return set.has(cls); },
        toArray() { return Array.from(set); }
    };
}

const rows = [
    {
        dataset: { paymentRow: "PAY-QA-1" },
        classList: createClassList(["bg-blue-50/50"]),
    },
    {
        dataset: { paymentRow: "PAY-QA-2" },
        classList: createClassList([]),
    },
];

let panel = null;
if (config.hasPanel) {
    const attrs = {};
    panel = {
        attrs,
        children: [{ id: "initial-node" }],
        setAttribute(k, v) { attrs[k] = String(v); },
        removeAttribute(k) { delete attrs[k]; },
        getAttribute(k) { return Object.prototype.hasOwnProperty.call(attrs, k) ? attrs[k] : null; },
        replaceChildren(...nodes) {
            if (config.replaceChildrenThrows) {
                throw new Error("DOM update failed");
            }
            replaceChildrenCalls.push(nodes);
            panel.children = nodes;
        },
    };
}

const targetLink = {
    href: config.linkHref,
    closest(selector) {
        return selector === "a[data-payment-review]" ? targetLink : null;
    },
};

const documentMock = {
    readyState: "loading",
    addEventListener(type, fn) {
        listeners[type] = listeners[type] || [];
        listeners[type].push(fn);
    },
    getElementById(id) {
        if (id === "payment-detail-panel") return panel;
        return null;
    },
    querySelector() { return null; },
    querySelectorAll(selector) {
        if (selector === "[data-payment-row]") return rows;
        return [];
    },
    importNode(node, deep) {
        return { imported: true, deep: Boolean(deep), node };
    },
};

const windowMock = {
    document: documentMock,
    location: {
        origin: "http://localhost",
        href: "http://localhost/admin/payments?inv=PAY-QA-1",
        assign(url) { assignCalls.push(url); },
    },
    history: {
        replaceState(state, title, url) {
            replaceStateCalls.push({ state, title, url });
        },
    },
    addEventListener() {},
};

class MockDOMParser {
    parseFromString(html, mimeType) {
        return {
            querySelector(selector) {
                if (selector !== "#payment-detail-panel") return null;
                if (!config.responseHasUpdatedPanel) return null;
                return {
                    childNodes: [{ tag: "div", text: config.updatedText || "Updated PAY-QA-2" }],
                };
            },
        };
    }
}

async function mockFetch(url, opts) {
    fetchCalls.push({ url, opts });
    if (config.fetchRejects) {
        throw new Error("Network failure");
    }
    return {
        ok: Boolean(config.responseOk),
        status: config.responseStatus || 200,
        async text() {
            return config.responseHtml || "<html></html>";
        },
    };
}

const context = vm.createContext({
    window: windowMock,
    document: documentMock,
    DOMParser: MockDOMParser,
    fetch: mockFetch,
    URL,
    Array,
    Set,
    Error,
    console,
    setTimeout,
    localStorage: { getItem() { return null; }, setItem() {} },
    confirm: () => true,
});
windowMock.DOMParser = MockDOMParser;
windowMock.fetch = mockFetch;
windowMock.URL = URL;

// Jalankan script.js sejumlah evalCount (default 2x untuk menguji guard idempoten)
const evalCount = config.evalCount || 2;
for (let i = 0; i < evalCount; i++) {
    vm.runInContext(scriptSource, context);
}

(async () => {
    let prevented = false;
    const clickEvent = {
        button: 0,
        ctrlKey: false,
        metaKey: false,
        shiftKey: false,
        altKey: false,
        target: targetLink,
        preventDefault() { prevented = true; },
    };

    const clickHandlers = listeners.click || [];
    for (const handler of clickHandlers) {
        await handler(clickEvent);
    }

    process.stdout.write(JSON.stringify({
        prevented,
        clickHandlerCount: clickHandlers.length,
        fetchCalls,
        assignCalls,
        replaceStateCalls,
        replaceChildrenCallCount: replaceChildrenCalls.length,
        panelChildren: panel ? panel.children : null,
        panelAriaBusy: panel ? panel.getAttribute("aria-busy") : null,
        rowClasses: rows.map(r => ({
            id: r.dataset.paymentRow,
            classes: r.classList.toArray(),
        })),
    }));
})().catch((err) => {
    console.error(err);
    process.exit(1);
});
"""

    node_bin = _find_node_binary()
    proc = subprocess.run(
        [node_bin, "-e", harness_js],
        input=json.dumps({"scriptSource": script_source, "config": scenario_config}),
        text=True,
        capture_output=True,
        check=True,
        timeout=15,
    )
    return json.loads(proc.stdout)


def test_admin_payments_fallback_redirect_when_panel_missing():
    """Skenario A: Saat #payment-detail-panel tidak ditemukan, jalankan fallback redirect."""
    result = _run_payment_review_js_harness({
        "hasPanel": False,
        "linkHref": "http://localhost/admin/payments?inv=PAY-QA-2",
    })

    assert result["prevented"] is True
    assert result["fetchCalls"] == []
    assert result["assignCalls"] == ["http://localhost/admin/payments?inv=PAY-QA-2"]
    assert result["replaceStateCalls"] == []


@pytest.mark.parametrize(
    "scenario_name,extra_cfg",
    [
        (
            "missing_panel_in_response",
            {
                "responseOk": True,
                "responseStatus": 200,
                "responseHasUpdatedPanel": False,
            },
        ),
        (
            "http_500_response",
            {
                "responseOk": False,
                "responseStatus": 500,
                "responseHasUpdatedPanel": True,
            },
        ),
        (
            "dom_replace_children_throws",
            {
                "responseOk": True,
                "responseStatus": 200,
                "responseHasUpdatedPanel": True,
                "replaceChildrenThrows": True,
            },
        ),
    ],
)
def test_admin_payments_fallback_redirect_when_panel_cannot_be_updated(
    scenario_name,
    extra_cfg,
):
    """Skenario B: Saat panel gagal diperbarui, aplikasi tidak gagal diam-diam dan fallback redirect berjalan."""
    cfg = {
        "hasPanel": True,
        "linkHref": "http://localhost/admin/payments?inv=PAY-QA-2",
        **extra_cfg,
    }
    result = _run_payment_review_js_harness(cfg)

    assert result["prevented"] is True, scenario_name
    assert len(result["fetchCalls"]) == 1, scenario_name
    assert result["assignCalls"] == ["http://localhost/admin/payments?inv=PAY-QA-2"], scenario_name
    assert result["replaceStateCalls"] == [], scenario_name


def test_admin_payments_normal_ajax_update_history_highlight_and_single_listener():
    """Skenario C: Saat panel tersedia dan AJAX sukses, update DOM/URL/highlight tanpa redirect dan tanpa listener ganda."""
    result = _run_payment_review_js_harness({
        "hasPanel": True,
        "linkHref": "http://localhost/admin/payments?inv=PAY-QA-2",
        "responseOk": True,
        "responseStatus": 200,
        "responseHasUpdatedPanel": True,
        "updatedText": "Detail PAY-QA-2",
        "evalCount": 2,
    })

    assert result["prevented"] is True
    assert result["assignCalls"] == []
    assert len(result["fetchCalls"]) == 1
    assert result["fetchCalls"][0]["url"] == "http://localhost/admin/payments?inv=PAY-QA-2"
    assert result["fetchCalls"][0]["opts"]["headers"] == {
        "X-Requested-With": "XMLHttpRequest"
    }
    assert result["replaceChildrenCallCount"] == 1
    assert result["panelChildren"][0]["imported"] is True
    assert result["panelChildren"][0]["node"]["text"] == "Detail PAY-QA-2"
    assert result["panelAriaBusy"] is None
    assert result["replaceStateCalls"] == [{
        "state": {},
        "title": "",
        "url": "http://localhost/admin/payments?inv=PAY-QA-2",
    }]
    assert result["rowClasses"] == [
        {"id": "PAY-QA-1", "classes": []},
        {"id": "PAY-QA-2", "classes": ["bg-blue-50/50"]},
    ]
