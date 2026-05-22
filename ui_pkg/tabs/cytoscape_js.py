"""
Cytoscape.js render template for the Graph tab.

Lives separately so the ~200-line JS string does not crowd graph_tab.py.
Uses sentinel tokens (__COLORS__ / __ELEMENTS__ / __PATH_SET__) instead
of f-string interpolation so the JS keeps its literal `{}` syntax
without the `{{...}}` doubling that f-strings require.
"""
import json


CYTOSCAPE_RENDER_JS = r"""
            (function() {
                const colors = __COLORS__;
                const container = document.getElementById('nm-cy');
                if (!container || typeof cytoscape === 'undefined') return;

                // Small color helpers used by the node gradient stops.
                function _hexToRgb(h) {
                    h = h.replace('#', '');
                    if (h.length === 3) h = h.split('').map(c => c + c).join('');
                    const n = parseInt(h, 16);
                    return { r: (n >> 16) & 255, g: (n >> 8) & 255, b: n & 255 };
                }
                function _rgbToHex(r, g, b) {
                    const c = v => Math.max(0, Math.min(255, Math.round(v)))
                        .toString(16).padStart(2, '0');
                    return '#' + c(r) + c(g) + c(b);
                }
                window._lighten = function(hex, amt) {
                    const { r, g, b } = _hexToRgb(hex);
                    return _rgbToHex(r + (255 - r) * amt,
                                     g + (255 - g) * amt,
                                     b + (255 - b) * amt);
                };
                window._darken = function(hex, amt) {
                    const { r, g, b } = _hexToRgb(hex);
                    return _rgbToHex(r * (1 - amt), g * (1 - amt), b * (1 - amt));
                };
                const _lighten = window._lighten;
                const _darken = window._darken;
                // Preserve node positions, zoom, and pan so edits / rebuilds
                // don't reset the layout or fling the camera back to origin.
                // We also persist positions to localStorage so positions survive
                // a full page refresh (Cytoscape instance is destroyed then).
                const POS_KEY = 'noteminds_graph_positions_v16';
                const VIEW_KEY = 'noteminds_graph_view_v16';
                const LAYOUT_VERSION = 'v16';
                // Drop any legacy position caches so half-migrated layouts
                // from earlier renders don't pin nodes in old spots.
                try {
                    for (let i = localStorage.length - 1; i >= 0; i--) {
                        const k = localStorage.key(i);
                        if (k && k.startsWith('noteminds_graph_') && k !== POS_KEY && k !== VIEW_KEY) {
                            localStorage.removeItem(k);
                        }
                    }
                } catch (e) { /* ignore */ }
                let oldPositions = {};
                let oldZoom = null, oldPan = null;
                const _versionMatch = window.__nmLayoutVersion === LAYOUT_VERSION;
                if (window.__nmCy) {
                    if (_versionMatch) {
                        window.__nmCy.nodes().forEach(n => {
                            oldPositions[n.id()] = n.position();
                        });
                        oldZoom = window.__nmCy.zoom();
                        oldPan = window.__nmCy.pan();
                    }
                    // Version mismatch → drop the live instance's positions
                    // too, otherwise the bump only takes effect after a reload.
                    window.__nmCy.destroy();
                } else {
                    // First render after page load — hydrate from localStorage
                    try {
                        const saved = localStorage.getItem(POS_KEY);
                        if (saved) oldPositions = JSON.parse(saved) || {};
                        const view = localStorage.getItem(VIEW_KEY);
                        if (view) {
                            const v = JSON.parse(view);
                            oldZoom = v.zoom; oldPan = v.pan;
                        }
                    } catch (e) { /* ignore */ }
                }
                window.__nmCy = cytoscape({
                    container: container,
                    elements: __ELEMENTS__,
                    style: [
                        {
                            // Obsidian-style: flat coloured dot, no border, label
                            // sits below and hides at low zoom so dense graphs
                            // stay readable.
                            selector: 'node.note',
                            style: {
                                'background-color': function(ele) {
                                    return colors[ele.data('category')] || '#8C8578';
                                },
                                'background-opacity': 1.0,
                                'label': 'data(label)',
                                'font-size': 10,
                                'font-family': 'Inter, system-ui, sans-serif',
                                'font-weight': 400,
                                'color': '#6B6557',
                                'text-valign': 'bottom',
                                'text-margin-y': 6,
                                'text-wrap': 'ellipsis',
                                'text-max-width': 110,
                                'min-zoomed-font-size': 9,
                                'width':  function(ele) {
                                    // Size by degree (Obsidian behavior): more
                                    // links → bigger dot. Falls back to centrality.
                                    const d = ele.degree();
                                    return Math.max(8, Math.min(28, 8 + d * 1.6));
                                },
                                'height': function(ele) {
                                    const d = ele.degree();
                                    return Math.max(8, Math.min(28, 8 + d * 1.6));
                                },
                                'border-width': 0,
                                'overlay-color': function(ele) {
                                    return colors[ele.data('category')] || '#8C8578';
                                },
                                'overlay-opacity': 0.0,
                                'overlay-padding': 6,
                                'transition-property': 'background-color, width, height, overlay-opacity, overlay-padding',
                                'transition-duration': '180ms',
                                'transition-timing-function': 'ease-out',
                            }
                        },
                        {
                            // Hubs are just bigger dots in the same flat colour —
                            // no border, no halo, no pulse.
                            selector: 'node.hub',
                            style: {
                                'width':  32,
                                'height': 32,
                                'font-size': 12,
                                'font-weight': 500,
                                'color': '#3D3929',
                                'z-index': 10,
                            }
                        },
                        {
                            // Goals — clearly distinct but still flat, no
                            // gradient. Bigger amber dot.
                            selector: 'node.goal',
                            style: {
                                'background-color': '#F59E0B',
                                'background-opacity': 1.0,
                                'border-width': 0,
                                'shape': 'ellipse',
                                'label': 'data(label)',
                                'font-size': 12,
                                'font-weight': 600,
                                'font-family': 'Inter, system-ui, sans-serif',
                                'color': '#78350F',
                                'text-valign': 'bottom',
                                'text-margin-y': 8,
                                'text-wrap': 'wrap',
                                'text-max-width': 160,
                                'min-zoomed-font-size': 7,
                                'width':  36,
                                'height': 36,
                                'z-index': 20,
                            }
                        },
                        {
                            selector: 'edge.goal',
                            style: {
                                'line-color': '#E2C9A0',
                                'width': 1.2,
                                'opacity': 0.55,
                                'curve-style': 'bezier',
                                'target-arrow-shape': 'none',
                            }
                        },
                        {
                            selector: 'node.concept',
                            style: {
                                'background-color': '#C96442',
                                'background-opacity': 1.0,
                                'border-width': 0,
                                'shape': 'ellipse',
                                'label': 'data(label)',
                                'font-size': 11,
                                'font-weight': 500,
                                'font-family': 'Inter, system-ui, sans-serif',
                                'color': '#C96442',
                                'text-valign': 'bottom',
                                'text-margin-y': 6,
                                'min-zoomed-font-size': 9,
                                'width': 14, 'height': 14,
                                'overlay-color': '#C96442',
                                'overlay-opacity': 0.0,
                                'overlay-padding': 6,
                                'transition-property': 'overlay-opacity, overlay-padding, width, height',
                                'transition-duration': '180ms',
                            }
                        },
                        {
                            selector: 'node.highlighted',
                            style: {
                                'overlay-color': '#C96442',
                                'overlay-opacity': 0.20,
                                'overlay-padding': 8,
                                'z-index': 25,
                            }
                        },
                        {
                            // On hover Obsidian brightens the node and shows its
                            // label even at low zoom — same trick here.
                            selector: 'node.nm-hover',
                            style: {
                                'overlay-opacity': 0.18,
                                'overlay-padding': 8,
                                'min-zoomed-font-size': 0,
                                'color': '#3D3929',
                                'font-weight': 600,
                                'z-index': 40,
                            }
                        },
                        {
                            selector: 'edge',
                            style: {
                                'line-color': '#9E9685',
                                'width': function(ele) {
                                    return 0.4 + 1.0 * (ele.data('weight') || 0.3);
                                },
                                'curve-style': 'bezier',
                                'opacity': 0.35,
                                'transition-property': 'line-color, width, opacity',
                                'transition-duration': '160ms',
                            }
                        },
                        {
                            selector: 'edge.concept',
                            style: {
                                'line-color': '#C9A48E',
                                'opacity': 0.45,
                            }
                        },
                        {
                            selector: 'edge.duplicate',
                            style: {
                                'line-color': '#DC2626',
                                'line-style': 'dashed',
                                'opacity': 0.9,
                            }
                        },
                        {
                            selector: 'edge.path',
                            style: {
                                'line-color': '#C96442',
                                'width': 2.5,
                                'opacity': 1.0,
                                'z-index': 10,
                            }
                        },
                        {
                            selector: 'edge.nm-hover',
                            style: {
                                'line-color': '#C96442',
                                'opacity': 0.95,
                                'width': 1.6,
                                'z-index': 12,
                            }
                        },
                        {
                            selector: '.nm-dim',
                            style: { 'opacity': 0.08 }
                        },
                        {
                            selector: 'node.nm-match',
                            style: {
                                'border-color': '#F59E0B',
                                'border-width': 4,
                                'overlay-color': '#F59E0B',
                                'overlay-opacity': 0.28,
                                'overlay-padding': 12,
                                'z-index': 20,
                            }
                        },
                        {
                            selector: 'node:selected',
                            style: {
                                'overlay-color': '#C96442',
                                'overlay-opacity': 0.22,
                                'overlay-padding': 10,
                            }
                        },
                    ],
                    layout: { name: 'preset' },
                    // Stronger mouse-wheel zoom — Cytoscape's default of 1 feels
                    // sluggish on dense graphs.
                    wheelSensitivity: 2.5,
                });
                // Tag the live instance with the current layout version so
                // a future bump (without page reload) invalidates positions.
                window.__nmLayoutVersion = LAYOUT_VERSION;

                // Restore known positions, then layout only the new nodes (no
                // saved position yet). Stops the camera from snapping back to
                // origin every time the graph is rebuilt.
                const newNodes = window.__nmCy.collection();
                window.__nmCy.nodes().forEach(n => {
                    const pos = oldPositions[n.id()];
                    if (pos) {
                        n.position(pos);
                    } else {
                        newNodes.merge(n);
                    }
                });
                // If a meaningful fraction of nodes lacks saved positions,
                // re-run the full layout — otherwise the newcomers get
                // centroid-placed next to neighbours and the graph ends up
                // half-laid-out, half-clumped.
                const _totalNodes = window.__nmCy.nodes().length;
                const _newRatio = _totalNodes > 0 ? newNodes.length / _totalNodes : 1;
                const _shouldFullLayout =
                    Object.keys(oldPositions).length === 0
                    || newNodes.length >= 5
                    || _newRatio >= 0.15;
                if (_shouldFullLayout) {
                    // Per-node connected-component size. Small clusters (3-4
                    // nodes) get pulled tighter; large ones (5+) get more room
                    // so labels don't overlap.
                    const compSize = {};
                    window.__nmCy.elements().components().forEach(function(comp) {
                        const sz = comp.nodes().length;
                        comp.nodes().forEach(function(n) {
                            compSize[n.id()] = sz;
                        });
                    });
                    const SMALL_CLUSTER_MAX = 3;  // 2..3 nodes ⇒ tight, 4+ ⇒ spread

                    // No grid pre-seed: it makes disconnected components snap
                    // to a rigid lattice that cose can't shake out. Let cose
                    // start from random positions — gives organic Obsidian-style
                    // clusters instead of a uniform grid.
                    // Uniform layout: same forces for every cluster regardless
                    // of size. Previous per-cluster-size branching produced
                    // a zoo — 3-node clusters stretched across the canvas,
                    // 15-node clusters glued into clumps. Constants give
                    // consistent density everywhere.
                    window.__nmCy.layout({
                        name: 'cose',
                        animate: 'end',
                        animationDuration: 600,
                        idealEdgeLength: 110,
                        nodeOverlap: 80,
                        nodeRepulsion: function() { return 400000; },
                        edgeElasticity: function() { return 80; },
                        gravity: 0.15,
                        gravityRange: 4.0,
                        componentSpacing: 140,
                        nestingFactor: 1.2,
                        padding: 60,
                        numIter: 2500,
                        coolingFactor: 0.97,
                        initialTemp: 220,
                        randomize: true,
                    }).run();
                } else if (newNodes.length > 0) {
                    // Seed each new node at the centroid of its already-placed
                    // neighbors, so a freshly extracted concept appears next to
                    // the cluster of notes it links, not at origin.
                    // Compute graph centroid + bounding radius for fallback
                    let gcx = 0, gcy = 0, ocount = 0, maxR = 200;
                    Object.keys(oldPositions).forEach(function(k) {
                        gcx += oldPositions[k].x; gcy += oldPositions[k].y; ocount++;
                    });
                    if (ocount > 0) { gcx /= ocount; gcy /= ocount; }
                    Object.keys(oldPositions).forEach(function(k) {
                        const dx = oldPositions[k].x - gcx;
                        const dy = oldPositions[k].y - gcy;
                        const r = Math.sqrt(dx*dx + dy*dy);
                        if (r > maxR) maxR = r;
                    });
                    newNodes.forEach(function(n) {
                        const neigh = n.neighborhood('node').filter(function(m) {
                            return !newNodes.contains(m) && oldPositions[m.id()];
                        });
                        if (neigh.length > 0) {
                            let sx = 0, sy = 0;
                            neigh.forEach(function(m) {
                                const p = m.position();
                                sx += p.x; sy += p.y;
                            });
                            const jitter = (Math.random() - 0.5) * 40;
                            n.position({
                                x: sx / neigh.length + jitter,
                                y: sy / neigh.length + jitter,
                            });
                        } else {
                            // No anchored neighbors → scatter on a ring outside
                            // the current graph, not at origin.
                            const a = Math.random() * 2 * Math.PI;
                            const r = maxR + 120 + Math.random() * 80;
                            n.position({
                                x: gcx + Math.cos(a) * r,
                                y: gcy + Math.sin(a) * r,
                            });
                        }
                    });
                    // No post-layout: cose on a subset re-centers the new
                    // nodes and pulls them away from the centroid we just set.
                    // Centroid + jitter is good enough; user can drag if needed.
                }

                // Restore (or re-apply) camera so a Rebuild doesn't snap the
                // view back to the auto-fit default.
                if (oldZoom !== null && oldPan) {
                    window.__nmCy.viewport({ zoom: oldZoom, pan: oldPan });
                }

                // Persist positions + view to localStorage so a page refresh
                // keeps the user's hand-tweaked layout.
                const _persist = () => {
                    try {
                        const positions = {};
                        window.__nmCy.nodes().forEach(n => {
                            positions[n.id()] = n.position();
                        });
                        localStorage.setItem(POS_KEY, JSON.stringify(positions));
                        localStorage.setItem(VIEW_KEY, JSON.stringify({
                            zoom: window.__nmCy.zoom(),
                            pan: window.__nmCy.pan(),
                        }));
                    } catch (e) { /* ignore quota errors */ }
                };
                // Save on drag, viewport, and after the auto layout settles
                window.__nmCy.on('dragfree', 'node', _persist);
                window.__nmCy.on('viewport', _persist);
                window.__nmCy.on('layoutstop', _persist);

                // Mark path edges if needed
                const pathSet = __PATH_SET__;
                if (pathSet.length > 1) {
                    for (let i = 0; i < pathSet.length - 1; i++) {
                        const a = pathSet[i], b = pathSet[i + 1];
                        const e = window.__nmCy.edges().filter(
                            e2 => (e2.data('source') === a && e2.data('target') === b)
                               || (e2.data('source') === b && e2.data('target') === a)
                        );
                        e.addClass('path');
                    }
                }

                window.__nmCy.on('tap', 'node', function(evt) {
                    const id = evt.target.id();
                    fetch('/_nm/graph/click?id=' + encodeURIComponent(id));
                });

                // Hover: pop the node, highlight its incident edges + neighbours,
                // and fade the rest so the local subgraph reads clearly.
                window.__nmCy.on('mouseover', 'node', function(evt) {
                    const n = evt.target;
                    const neigh = n.closedNeighborhood();
                    window.__nmCy.elements().difference(neigh).addClass('nm-dim');
                    n.addClass('nm-hover');
                    n.connectedEdges().addClass('nm-hover');
                });
                window.__nmCy.on('mouseout', 'node', function(evt) {
                    const n = evt.target;
                    window.__nmCy.elements().removeClass('nm-dim');
                    n.removeClass('nm-hover');
                    n.connectedEdges().removeClass('nm-hover');
                });

                // Clear any leftover hub pulse from previous styles.
                if (window.__nmHubPulse) {
                    clearInterval(window.__nmHubPulse);
                    window.__nmHubPulse = null;
                }
            })();
"""


def build_render_js(elements: list,
                    category_color: dict,
                    path_ids: list | None = None) -> str:
    """Return the JS string to pass to ui.run_javascript() in graph_tab."""
    return (CYTOSCAPE_RENDER_JS
        .replace('__COLORS__', json.dumps(category_color))
        .replace('__ELEMENTS__', json.dumps(elements, ensure_ascii=False))
        .replace('__PATH_SET__', json.dumps(path_ids or [])))
