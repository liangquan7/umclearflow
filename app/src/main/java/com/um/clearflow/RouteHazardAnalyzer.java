package com.um.clearflow;

import org.osmdroid.util.GeoPoint;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Locale;

/**
 * Pure route-hazard logic for the safe-route feature (FR 4.2), kept free of Android UI classes
 * so it can be unit-tested on the JVM. Road routes come from an injected {@link RoadRouter};
 * MapFragment supplies the HTTP implementation, tests supply a fake.
 */
final class RouteHazardAnalyzer {

    // Route result states
    static final int ROUTE_SAFE_ROAD = 0;
    static final int ROUTE_DETOUR_ROAD = 1;
    static final int ROUTE_STRAIGHT_ESTIMATE = 2;
    static final int ROUTE_BLOCKED = 3;

    private RouteHazardAnalyzer() {}

    /** Supplies road routes; returns an empty list when the routing service is unreachable. */
    interface RoadRouter {
        List<RoadRoute> fetch(List<GeoPoint> coords, boolean alternatives);
    }

    static class RoadRoute {
        final List<GeoPoint> points;
        final double distanceM;
        final double durationS;

        RoadRoute(List<GeoPoint> points, double distanceM, double durationS) {
            this.points = points;
            this.distanceM = distanceM;
            this.durationS = durationS;
        }
    }

    static class RouteResult {
        final List<GeoPoint> points;
        final int state;
        final String note;      // hazard affecting the direct route
        final String endpointWarning;
        final double distanceM; // <0 = unknown
        final double durationS;

        RouteResult(List<GeoPoint> points, int state, String note, String endpointWarning,
                    double distanceM, double durationS) {
            this.points = points;
            this.state = state;
            this.note = note;
            this.endpointWarning = endpointWarning;
            this.distanceM = distanceM;
            this.durationS = durationS;
        }
    }

    static double radiusOf(HazardReport h) {
        return "Critical".equalsIgnoreCase(h.severity) ? 95.0 : 55.0;
    }

    /**
     * Titles of active hazards sitting on the origin/destination, joined with "; ".
     * Empty string when there are none.
     */
    static String endpointWarning(GeoPoint start, GeoPoint end, List<HazardReport> reports) {
        return splitHazards(start, end, reports, new ArrayList<>());
    }

    /**
     * Hazards sitting on the origin/destination themselves cannot be bypassed: warn, don't block.
     * Adds every other active hazard to {@code avoidable} and returns the endpoint warning text.
     */
    private static String splitHazards(GeoPoint start, GeoPoint end, List<HazardReport> reports,
                                       List<HazardReport> avoidable) {
        StringBuilder terminalNote = new StringBuilder();
        for (HazardReport h : reports) {
            if ("Resolved".equalsIgnoreCase(h.status)) continue;
            GeoPoint hp = new GeoPoint(h.latitude, h.longitude);
            double r = radiusOf(h);
            if (hp.distanceToAsDouble(start) < r || hp.distanceToAsDouble(end) < r) {
                if (terminalNote.length() > 0) terminalNote.append("; ");
                terminalNote.append(h.title);
            } else {
                avoidable.add(h);
            }
        }
        return terminalNote.length() > 0 ? terminalNote.toString() : "";
    }

    /** Runs on a background thread when {@code router} does network I/O. */
    static RouteResult computeRoute(GeoPoint start, GeoPoint end,
                                    List<HazardReport> reports, RoadRouter router) {
        List<HazardReport> avoidable = new ArrayList<>();
        String terminal = splitHazards(start, end, reports, avoidable);

        List<RoadRoute> roads = router.fetch(Arrays.asList(start, end), true);
        HazardReport firstHit = null;
        for (int i = 0; i < roads.size(); i++) {
            HazardReport hit = findHit(roads.get(i).points, avoidable);
            if (hit == null) {
                return new RouteResult(roads.get(i).points,
                        i == 0 ? ROUTE_SAFE_ROAD : ROUTE_DETOUR_ROAD,
                        firstHit == null ? "" : firstHit.title + " (" + firstHit.hazardType + ")", terminal,
                        roads.get(i).distanceM, roads.get(i).durationS);
            }
            if (i == 0) firstHit = hit;
        }

        if (!roads.isEmpty() && firstHit != null) {
            // Direct road(s) blocked: re-route through a via-point offset sideways from the hazard
            for (GeoPoint via : detourWaypoints(firstHit, start, end)) {
                List<RoadRoute> detour = router.fetch(Arrays.asList(start, via, end), false);
                if (!detour.isEmpty() && findHit(detour.get(0).points, avoidable) == null) {
                    return new RouteResult(detour.get(0).points, ROUTE_DETOUR_ROAD,
                            firstHit.title + " (" + firstHit.hazardType + ")", terminal,
                            detour.get(0).distanceM, detour.get(0).durationS);
                }
            }
            return new RouteResult(roads.get(0).points, ROUTE_BLOCKED,
                    firstHit.title + " (" + firstHit.hazardType + ")", terminal,
                    roads.get(0).distanceM, roads.get(0).durationS);
        }

        // Road routing service unreachable (offline): geometric corridor estimate, clearly labelled
        List<List<GeoPoint>> candidates = geometricCandidates(start, end);
        HazardReport directHit = null;
        for (int i = 0; i < candidates.size(); i++) {
            HazardReport hit = findHit(candidates.get(i), avoidable);
            if (hit == null) {
                return new RouteResult(candidates.get(i), ROUTE_STRAIGHT_ESTIMATE, "", terminal, -1, -1);
            }
            if (i == 0) directHit = hit;
        }
        return new RouteResult(candidates.get(0), ROUTE_BLOCKED,
                directHit != null ? directHit.title + " (" + directHit.hazardType + ")" : "", terminal, -1, -1);
    }

    /** Status line shown under the map for a computed route. */
    static String statusText(RouteResult r, String targetName, String mobility) {
        if (r.points.isEmpty()) {
            return "Route unavailable. Check current conditions and official UM guidance.";
        }

        String stats = r.distanceM >= 0
                ? String.format(Locale.US, "%.0f m, ~%.0f min", r.distanceM, Math.max(1.0, r.durationS / 60.0))
                : "distance unknown";
        String access = mobility.contains("Wheelchair")
                ? " Ramps/steps/accessibility are NOT checked by this route." : "";
        String terminal = r.endpointWarning.isEmpty() ? ""
                : " ⚠️ Hazard reported at start/destination: " + r.endpointWarning + ".";
        String verify = " Based only on reports on this device; verify conditions and official UM guidance before moving.";

        switch (r.state) {
            case ROUTE_SAFE_ROAD:
                return "🟢 Road route avoiding recorded hazards (" + stats + ") → " + targetName
                        + "." + terminal + access + verify;
            case ROUTE_DETOUR_ROAD:
                return "🔵 The direct road crosses [" + r.note + "]. Detour road route shown ("
                        + stats + ") → " + targetName + "." + terminal + access + verify;
            case ROUTE_STRAIGHT_ESTIMATE:
                return "🟠 Road routing unavailable (offline?). Straight-line corridor estimate only → "
                        + targetName + "; it may cross buildings or water." + terminal + access + verify;
            default:
                return "🚨 Every candidate route crosses a locally recorded active hazard"
                        + (r.note.isEmpty() ? "" : " [" + r.note + "]")
                        + "." + terminal + " Follow current official UM instructions; if in immediate danger use SOS.";
        }
    }

    static List<List<GeoPoint>> geometricCandidates(GeoPoint start, GeoPoint end) {
        double midLat = (start.getLatitude() + end.getLatitude()) / 2.0;
        double midLon = (start.getLongitude() + end.getLongitude()) / 2.0;
        double dLat = end.getLatitude() - start.getLatitude();
        double dLon = end.getLongitude() - start.getLongitude();
        double len = Math.hypot(dLat, dLon);
        double normLat = len > 1e-5 ? -dLon / len : 0.0020;
        double normLon = len > 1e-5 ? dLat / len : 0.0020;

        List<List<GeoPoint>> c = new ArrayList<>();
        c.add(Arrays.asList(start, new GeoPoint(midLat, midLon), end));
        c.add(Arrays.asList(start,
                new GeoPoint(midLat + normLat * 0.0020, midLon + normLon * 0.0020), end));
        c.add(Arrays.asList(start,
                new GeoPoint(midLat - normLat * 0.0022, midLon - normLon * 0.0022), end));
        return c;
    }

    static List<GeoPoint> detourWaypoints(HazardReport h, GeoPoint start, GeoPoint end) {
        double lat = h.latitude;
        double lon = h.longitude;
        double cosLat = Math.cos(Math.toRadians(lat));
        double dLat = end.getLatitude() - start.getLatitude();
        double dLonScaled = (end.getLongitude() - start.getLongitude()) * cosLat;
        double len = Math.hypot(dLat, dLonScaled);
        if (len < 1e-9) return Collections.emptyList();
        double nLat = -dLonScaled / len;
        double nLon = dLat / len;
        double offMeters = radiusOf(h) + 80.0;
        double offLat = offMeters / 111320.0;
        double offLon = offMeters / (111320.0 * cosLat);
        return Arrays.asList(
                new GeoPoint(lat + nLat * offLat, lon + nLon * offLon),
                new GeoPoint(lat - nLat * offLat, lon - nLon * offLon));
    }

    /** Densify to 10 m so a long segment cannot jump over a hazard circle. */
    static List<GeoPoint> densifyRoute(List<GeoPoint> waypoints, double stepMeters) {
        List<GeoPoint> dense = new ArrayList<>();
        for (int i = 0; i < waypoints.size() - 1; i++) {
            GeoPoint a = waypoints.get(i);
            GeoPoint b = waypoints.get(i + 1);
            double dist = a.distanceToAsDouble(b);
            int steps = Math.max(1, (int) Math.ceil(dist / stepMeters));
            for (int s = 0; s < steps; s++) {
                double ratio = (double) s / steps;
                dense.add(new GeoPoint(
                        a.getLatitude() + ratio * (b.getLatitude() - a.getLatitude()),
                        a.getLongitude() + ratio * (b.getLongitude() - a.getLongitude())));
            }
        }
        if (!waypoints.isEmpty()) {
            dense.add(waypoints.get(waypoints.size() - 1));
        }
        return dense;
    }

    static HazardReport findHit(List<GeoPoint> route, List<HazardReport> hazards) {
        List<GeoPoint> dense = densifyRoute(route, 10.0);
        for (HazardReport h : hazards) {
            GeoPoint hp = new GeoPoint(h.latitude, h.longitude);
            double radius = radiusOf(h);
            for (GeoPoint p : dense) {
                if (p.distanceToAsDouble(hp) < radius) return h;
            }
        }
        return null;
    }
}
