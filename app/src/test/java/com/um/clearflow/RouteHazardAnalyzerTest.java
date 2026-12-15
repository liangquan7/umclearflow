package com.um.clearflow;

import org.junit.Test;
import org.osmdroid.util.GeoPoint;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

public class RouteHazardAnalyzerTest {

    // Start and destination ~556 m apart (0.005° latitude); 0.001° latitude ≈ 111 m.
    private static final GeoPoint START = new GeoPoint(3.1200, 101.6500);
    private static final GeoPoint END = new GeoPoint(3.1250, 101.6500);

    /** Straight road through the midpoint, where the mid-route hazard sits. */
    private static final List<GeoPoint> STRAIGHT = Arrays.asList(START, END);
    /** Road that bends ~330 m east, well clear of the midpoint. */
    private static final List<GeoPoint> EAST = Arrays.asList(START,
            new GeoPoint(3.1200, 101.6530), new GeoPoint(3.1250, 101.6530), END);

    private static final String WARNING = "⚠️ Hazard reported at start/destination";
    private static final String TARGET = "Test Shelter";
    private static final String WALKING = "🚶 Walking (Pedestrian / Covered Walkway)";

    // ------------------------------------------------------------------ Route types (required)

    @Test
    public void directRouteKeepsEndpointWarning() {
        List<HazardReport> hazards = Collections.singletonList(destinationHazard());
        RouteHazardAnalyzer.RouteResult r = RouteHazardAnalyzer.computeRoute(START, END, hazards,
                (coords, alt) -> Collections.singletonList(road(STRAIGHT, 560, 420)));

        assertEquals(RouteHazardAnalyzer.ROUTE_SAFE_ROAD, r.state);
        assertTrue(r.endpointWarning.contains("Flooded shelter entrance"));
        assertEquals("", r.note);
        assertEquals(560, r.distanceM, 0.0);

        String status = RouteHazardAnalyzer.statusText(r, TARGET, WALKING);
        assertTrue(status.startsWith("🟢"));
        assertTrue(status.contains(WARNING));
    }

    @Test
    public void detourRouteKeepsEndpointWarning() {
        List<HazardReport> hazards = Arrays.asList(destinationHazard(), midRouteHazard());
        RouteHazardAnalyzer.RouteResult r = RouteHazardAnalyzer.computeRoute(START, END, hazards,
                (coords, alt) -> Arrays.asList(road(STRAIGHT, 560, 420), road(EAST, 1200, 900)));

        assertEquals(RouteHazardAnalyzer.ROUTE_DETOUR_ROAD, r.state);
        assertEquals("Fallen tree on main road (Blocked Drain)", r.note);
        assertTrue(r.endpointWarning.contains("Flooded shelter entrance"));
        assertSame(EAST, r.points);

        String status = RouteHazardAnalyzer.statusText(r, TARGET, WALKING);
        assertTrue(status.startsWith("🔵"));
        assertTrue(status.contains("[Fallen tree on main road (Blocked Drain)]"));
        assertTrue(status.contains(WARNING));
    }

    @Test
    public void offlineEstimateKeepsEndpointWarning() {
        List<HazardReport> hazards = Collections.singletonList(destinationHazard());
        RouteHazardAnalyzer.RouteResult r = RouteHazardAnalyzer.computeRoute(START, END, hazards,
                (coords, alt) -> Collections.emptyList());

        assertEquals(RouteHazardAnalyzer.ROUTE_STRAIGHT_ESTIMATE, r.state);
        assertTrue(r.endpointWarning.contains("Flooded shelter entrance"));
        assertEquals(-1, r.distanceM, 0.0);
        assertEquals(-1, r.durationS, 0.0);
        assertEquals("", r.note);

        String status = RouteHazardAnalyzer.statusText(r, TARGET, WALKING);
        assertTrue(status.startsWith("🟠"));
        assertTrue(status.contains(WARNING));
    }

    @Test
    public void blockedRouteKeepsEndpointWarning() {
        List<HazardReport> hazards = Arrays.asList(destinationHazard(), midRouteHazard());
        List<List<GeoPoint>> requests = new ArrayList<>();
        // Every request, including the via-point detours, comes back through the hazard.
        RouteHazardAnalyzer.RouteResult r = RouteHazardAnalyzer.computeRoute(START, END, hazards,
                (coords, alt) -> {
                    requests.add(coords);
                    return Collections.singletonList(road(STRAIGHT, 560, 420));
                });

        assertEquals(RouteHazardAnalyzer.ROUTE_BLOCKED, r.state);
        assertEquals("Fallen tree on main road (Blocked Drain)", r.note);
        assertTrue(r.endpointWarning.contains("Flooded shelter entrance"));
        assertEquals(3, requests.size()); // direct + 2 via-point detours
        assertEquals(3, requests.get(1).size());

        String status = RouteHazardAnalyzer.statusText(r, TARGET, WALKING);
        assertTrue(status.startsWith("🚨"));
        assertTrue(status.contains("[Fallen tree on main road (Blocked Drain)]"));
        assertTrue(status.contains(WARNING));
    }

    // ------------------------------------------------------------------ Extra cases

    @Test
    public void viaPointDetourIsUsedWhenAlternativesAllCrossHazard() {
        List<HazardReport> hazards = Arrays.asList(destinationHazard(), midRouteHazard());
        RouteHazardAnalyzer.RouteResult r = RouteHazardAnalyzer.computeRoute(START, END, hazards,
                (coords, alt) -> coords.size() == 3
                        ? Collections.singletonList(road(EAST, 1300, 1000))
                        : Collections.singletonList(road(STRAIGHT, 560, 420)));

        assertEquals(RouteHazardAnalyzer.ROUTE_DETOUR_ROAD, r.state);
        assertEquals("Fallen tree on main road (Blocked Drain)", r.note);
        assertEquals(1300, r.distanceM, 0.0);
        assertTrue(r.endpointWarning.contains("Flooded shelter entrance"));
    }

    @Test
    public void endpointHazardIsNotTreatedAsObstacle() {
        HazardReport atStart = hazard("H-START", "Drain overflow at gate", "Critical", "Submitted",
                3.1201, 101.6500); // ~11 m from start
        RouteHazardAnalyzer.RouteResult r = RouteHazardAnalyzer.computeRoute(START, END,
                Collections.singletonList(atStart),
                (coords, alt) -> Collections.singletonList(road(STRAIGHT, 560, 420)));

        assertEquals(RouteHazardAnalyzer.ROUTE_SAFE_ROAD, r.state);
        assertEquals("Drain overflow at gate", r.endpointWarning);
    }

    @Test
    public void resolvedHazardIsIgnored() {
        List<HazardReport> hazards = Arrays.asList(
                hazard("H-R1", "Old flood at shelter", "Critical", "Resolved", 3.1251, 101.6500),
                hazard("H-R2", "Old tree on main road", "Critical", "Resolved", 3.1225, 101.6500));
        RouteHazardAnalyzer.RouteResult r = RouteHazardAnalyzer.computeRoute(START, END, hazards,
                (coords, alt) -> Collections.singletonList(road(STRAIGHT, 560, 420)));

        assertEquals(RouteHazardAnalyzer.ROUTE_SAFE_ROAD, r.state);
        assertEquals("", r.endpointWarning);
        assertEquals("", r.note);
        assertEquals("", RouteHazardAnalyzer.endpointWarning(START, END, hazards));
    }

    @Test
    public void startAndDestinationHazardsAreJoined() {
        List<HazardReport> hazards = Arrays.asList(
                hazard("H-A", "A", "Medium", "Submitted", 3.1201, 101.6500),
                midRouteHazard(),
                hazard("H-B", "B", "Medium", "Verified", 3.1251, 101.6500));

        assertEquals("A; B", RouteHazardAnalyzer.endpointWarning(START, END, hazards));
    }

    @Test
    public void criticalHazardUsesWiderEndpointRadius() {
        // ~80 m north of the destination: inside the 95 m Critical radius, outside the 55 m Medium one.
        HazardReport critical = hazard("H-C", "Critical nearby", "Critical", "Submitted", 3.12572, 101.6500);
        HazardReport medium = hazard("H-M", "Medium nearby", "Medium", "Submitted", 3.12572, 101.6500);

        assertEquals(95.0, RouteHazardAnalyzer.radiusOf(critical), 0.0);
        assertEquals(55.0, RouteHazardAnalyzer.radiusOf(medium), 0.0);
        assertEquals("Critical nearby",
                RouteHazardAnalyzer.endpointWarning(START, END, Arrays.asList(critical, medium)));
    }

    @Test
    public void noEndpointHazardMeansNoWarningText() {
        RouteHazardAnalyzer.RouteResult r = RouteHazardAnalyzer.computeRoute(START, END,
                Collections.singletonList(midRouteHazard()),
                (coords, alt) -> Arrays.asList(road(STRAIGHT, 560, 420), road(EAST, 1200, 900)));

        assertEquals(RouteHazardAnalyzer.ROUTE_DETOUR_ROAD, r.state);
        assertEquals("", r.endpointWarning);
        assertFalse(RouteHazardAnalyzer.statusText(r, TARGET, WALKING).contains("⚠️"));
    }

    @Test
    public void emptyRouteShowsUnavailableMessage() {
        RouteHazardAnalyzer.RouteResult r = new RouteHazardAnalyzer.RouteResult(
                Collections.emptyList(), RouteHazardAnalyzer.ROUTE_STRAIGHT_ESTIMATE, "", "", -1, -1);

        assertEquals("Route unavailable. Check current conditions and official UM guidance.",
                RouteHazardAnalyzer.statusText(r, TARGET, WALKING));
    }

    @Test
    public void statusTextMatchesExistingWording() {
        RouteHazardAnalyzer.RouteResult safe = new RouteHazardAnalyzer.RouteResult(
                STRAIGHT, RouteHazardAnalyzer.ROUTE_SAFE_ROAD, "", "Flooded shelter entrance", 560, 420);
        assertEquals("🟢 Road route avoiding recorded hazards (560 m, ~7 min) → Test Shelter."
                        + " ⚠️ Hazard reported at start/destination: Flooded shelter entrance."
                        + " Based only on reports on this device; verify conditions and official UM guidance before moving.",
                RouteHazardAnalyzer.statusText(safe, TARGET, WALKING));

        RouteHazardAnalyzer.RouteResult offline = new RouteHazardAnalyzer.RouteResult(
                STRAIGHT, RouteHazardAnalyzer.ROUTE_STRAIGHT_ESTIMATE, "", "", -1, -1);
        assertEquals("🟠 Road routing unavailable (offline?). Straight-line corridor estimate only → Test Shelter;"
                        + " it may cross buildings or water."
                        + " Ramps/steps/accessibility are NOT checked by this route."
                        + " Based only on reports on this device; verify conditions and official UM guidance before moving.",
                RouteHazardAnalyzer.statusText(offline, TARGET, "♿ Wheelchair / Barrier-Free Ramp"));

        RouteHazardAnalyzer.RouteResult blocked = new RouteHazardAnalyzer.RouteResult(
                STRAIGHT, RouteHazardAnalyzer.ROUTE_BLOCKED, "Tree (Fallen Tree)", "Gate flood", 560, 420);
        assertEquals("🚨 Every candidate route crosses a locally recorded active hazard [Tree (Fallen Tree)]."
                        + " ⚠️ Hazard reported at start/destination: Gate flood."
                        + " Follow current official UM instructions; if in immediate danger use SOS.",
                RouteHazardAnalyzer.statusText(blocked, TARGET, WALKING));
    }

    // ------------------------------------------------------------------ Helpers

    /** Medium hazard ~11 m from the destination. */
    private static HazardReport destinationHazard() {
        return hazard("H-DEST", "Flooded shelter entrance", "Medium", "Submitted", 3.1251, 101.6500);
    }

    /** Medium hazard on the straight road's midpoint, ~278 m from both ends. */
    private static HazardReport midRouteHazard() {
        return hazard("H-MID", "Fallen tree on main road", "Medium", "Submitted", 3.1225, 101.6500);
    }

    private static HazardReport hazard(String id, String title, String severity, String status,
                                       double lat, double lon) {
        return new HazardReport(id, title, "desc", "loc", "Blocked Drain", severity, status,
                lat, lon, "2026-12-16 10:00", 0, 0.0, "");
    }

    private static RouteHazardAnalyzer.RoadRoute road(List<GeoPoint> points, double distanceM, double durationS) {
        return new RouteHazardAnalyzer.RoadRoute(points, distanceM, durationS);
    }
}
