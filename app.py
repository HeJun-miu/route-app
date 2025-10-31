import os
from pathlib import Path
from flask import Flask, render_template, request, flash
import osmnx as ox
import networkx as nx
import folium

# ---------- Flask setup ----------
app = Flask(__name__)
app.secret_key = "dev-secret"  # replace for production

# ---------- Data / Cache ----------
DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)
GRAPH_PATH = DATA_DIR / "klang_valley_drive.graphml"

# ---------- Build or load the driving graph ----------
def load_drive_graph():
    """Load cached driving graph or download & cache one that covers UPM to KLCC."""
    if GRAPH_PATH.exists():
        G = ox.load_graphml(GRAPH_PATH)
    else:
        # Use a union of nearby administrative areas to cover UPM <-> KLCC (Klang Valley)
        places = [
    "Federal Territory of Kuala Lumpur, Malaysia",
    "Selangor, Malaysia",
    "Putrajaya, Malaysia",
]
        G = ox.graph_from_place(places, network_type="drive", simplify=True)

        G = ox.project_graph(G)    

        # Ensure 'length' on edges (meters) exists
        G = ox.distance.add_edge_lengths(G)
        ox.save_graphml(G, GRAPH_PATH)
    # Safety: ensure length exists even when loading from cache
    if "length" not in next(iter(G.edges(data=True)))[-1]:
        G = ox.distance.add_edge_lengths(G)
    return G

G = load_drive_graph()

# ---------- Helpers ----------
def geocode_point(query: str):
    """Geocode a place name to (lat, lon). Raises if not found."""
    lat, lon = ox.geocode(query)  # uses Nominatim under the hood
    return (lat, lon)

def nearest_node(G, latlon):
    """Get nearest graph node to (lat, lon)."""
    lat, lon = latlon
    return ox.distance.nearest_nodes(G, X=lon, Y=lat)

def great_circle_m(u, v):
    """Heuristic (meters): great-circle distance between nodes u and v."""
    y1, x1 = G.nodes[u]["y"], G.nodes[u]["x"]
    y2, x2 = G.nodes[v]["y"], G.nodes[v]["x"]
    return ox.distance.great_circle_vec(y1, x1, y2, x2)

def compute_route_astar(G, orig_node, dest_node):
    """Shortest path by A* using edge length (meters) and great-circle heuristic."""
    route_nodes = nx.astar_path(G, orig_node, dest_node, heuristic=great_circle_m, weight="length")
    # Sum edge lengths along the path
    total_m = nx.path_weight(G, route_nodes, weight="length")
    return route_nodes, total_m

def make_folium_map(G, route_nodes, a_latlon, b_latlon):
    """Create a Folium map with the route polyline and A/B markers."""
    # Route coordinates
    coords = [(G.nodes[n]["y"], G.nodes[n]["x"]) for n in route_nodes]

    # Center map roughly at route midpoint
    mid = coords[len(coords)//2]
    m = folium.Map(location=mid, zoom_start=12, tiles="OpenStreetMap")

    # Polyline for route
    folium.PolyLine(coords, weight=6, opacity=0.9).add_to(m)

    # Markers
    folium.Marker(a_latlon, tooltip="Point A", popup=str(a_latlon)).add_to(m)
    folium.Marker(b_latlon, tooltip="Point B", popup=str(b_latlon)).add_to(m)

    # Fit bounds to route
    m.fit_bounds(coords, padding=(20, 20))
    return m._repr_html_()  # safe to embed in template

# ---------- Routes ----------
@app.route("/", methods=["GET", "POST"])
def index():
    route_map_html = None
    distance_km = None
    a_query = b_query = ""

    if request.method == "POST":
        a_query = (request.form.get("point_a") or "").strip()
        b_query = (request.form.get("point_b") or "").strip()

        if not a_query or not b_query:
            flash("Please enter both Point A and Point B.")
        else:
            try:
                a_latlon = geocode_point(a_query)
                b_latlon = geocode_point(b_query)

                a_node = nearest_node(G, a_latlon)
                b_node = nearest_node(G, b_latlon)

                route_nodes, total_m = compute_route_astar(G, a_node, b_node)
                distance_km = round(total_m / 1000.0, 3)

                route_map_html = make_folium_map(G, route_nodes, a_latlon, b_latlon)
            except Exception as e:
                flash(f"Routing failed: {e}")

    return render_template(
        "index.html",
        route_map_html=route_map_html,
        distance_km=distance_km,
        a_query=a_query,
        b_query=b_query,
    )

if __name__ == "__main__":
    # Run locally
    app.run(debug=True)
