package com.um.clearflow;

import org.junit.Test;

import java.util.List;

import static org.junit.Assert.*;

/**
 * Unit test suite verifying FR 1.1 - FR 5.3 core business logic in CampusRepository.
 */
public class ExampleUnitTest {

    @Test
    public void testAdminPinSaltedHashAndLockout_FR1_3() {
        CampusRepository repo = CampusRepository.getInstance();
        repo.switchToStudentRole();
        assertFalse(repo.isAdmin());

        // Wrong PIN should be rejected
        assertFalse(repo.authenticateAndSetAdmin("WRONG1"));
        assertFalse(repo.isAdmin());

        // Correct default PIN (UM2026 -> salted SHA-256) must immediately set admin role synchronously
        assertTrue(repo.authenticateAndSetAdmin("UM2026"));
        assertTrue(repo.isAdmin());

        // Switch back to student and verify 5 failed attempts trigger 60s lockout
        repo.switchToStudentRole();
        for (int i = 0; i < 5; i++) {
            assertFalse(repo.authenticateAndSetAdmin("BADPIN" + i));
        }
        assertTrue("Lockout timer should be active after 5 wrong PINs",
                repo.getPinLockoutRemainingMs() > 0);
        // Even correct PIN is rejected while locked out
        assertFalse(repo.authenticateAndSetAdmin("UM2026"));
    }

    @Test
    public void testHaversineDistanceCalculation_FR2_1_FR4_2() {
        // Same point = 0m
        double d0 = CampusRepository.calculateDistanceMeters(3.1281, 101.6505, 3.1281, 101.6505);
        assertEquals(0.0, d0, 0.01);

        // Two points ~25m apart at FCSIT (within 50m duplicate auto-merge radius)
        double dNear = CampusRepository.calculateDistanceMeters(3.12810, 101.65050, 3.12825, 101.65060);
        assertTrue("Points should be within 50m merge threshold", dNear > 5.0 && dNear < 50.0);

        // FCSIT to KK8 (~320m apart)
        double dFcsitToKk8 = CampusRepository.calculateDistanceMeters(3.1281, 101.6505, 3.1302, 101.6485);
        assertTrue("FCSIT to KK8 should be between 200m and 500m", dFcsitToKk8 > 200.0 && dFcsitToKk8 < 500.0);
    }

    @Test
    public void testVisionFallbackTriageAndCategories_FR3_1() {
        CampusRepository repo = CampusRepository.getInstance();
        repo.updateWeatherMetrics(8.5, 22.0); // Heavy rain

        CampusRepository.TriageResult floodRes = repo.runVisionTriage(null, 0, "Deep water blocking road");
        assertEquals("Flash Flood", floodRes.detectedType);
        assertEquals("Critical", floodRes.severity);

        CampusRepository.TriageResult drainRes = repo.runVisionTriage(null, 1, "Blocked drain grate");
        assertEquals("Blocked Drain", drainRes.detectedType);
        assertEquals("Critical", drainRes.severity);

        CampusRepository.TriageResult treeRes = repo.runVisionTriage(null, 2, "Minor branch on grass");
        assertEquals("Fallen Tree", treeRes.detectedType);
        assertEquals("Medium", treeRes.severity);

        CampusRepository.TriageResult slopeRes = repo.runVisionTriage(null, 3, "Slope soil movement");
        assertEquals("Slope / Landslide", slopeRes.detectedType);
        assertEquals("Critical", slopeRes.severity);
    }

    @Test
    public void realReportsMergeLocallyWithoutMergingIntoDemoSeed()
            throws InterruptedException {
        CampusRepository repo = CampusRepository.getInstance();

        repo.addReport(new HazardReport(
                "CF-TEST-REAL", "Blocked drain at FCSIT", "Water on the walkway",
                "FCSIT & Central Library", "Blocked Drain", "Medium", "Submitted",
                3.12810, 101.65050, "Today, 14:55", 1, 0.8, "Field report"
        ));
        repo.addReport(new HazardReport(
                "CF-TEST-NEARBY", "Overflowing drain at FCSIT", "Water rising",
                "FCSIT & Central Library", "Blocked Drain", "Critical", "Submitted",
                3.12815, 101.65055, "Today, 15:00", 1, 0.9, "Field report"
        ));

        long deadline = System.nanoTime()
                + java.util.concurrent.TimeUnit.SECONDS.toNanos(3);
        while (!repo.hasUpvoted("CF-TEST-REAL") && System.nanoTime() < deadline) {
            Thread.sleep(20);
        }

        assertTrue(repo.hasUpvoted("CF-TEST-REAL"));
        assertFalse(repo.hasUpvoted("CF-102"));

        String csv = repo.exportReportsToCsv();
        assertTrue(csv.contains(
                "\"CF-TEST-REAL\",\"Blocked drain at FCSIT\",\"Blocked Drain\",\"Critical\","));
        assertFalse(csv.contains("\"CF-TEST-NEARBY\","));
    }

    @Test
    public void locallyCountedVotesDoNotResolveCriticalReport()
            throws InterruptedException {
        CampusRepository repo = CampusRepository.getInstance();
        String id = "CF-TEST-CRITICAL";
        repo.addReport(new HazardReport(
                id, "Flood near a walkway", "Test report", "Test Zone",
                "Flash Flood", "Critical", "Submitted",
                4.5, 101.9, "Today, 15:00", 1, 0.8, "Field report"
        ));
        for (int i = 0; i < 3; i++) {
            repo.voteResolveReport(id);
        }

        String expectedRow = "\"CF-TEST-CRITICAL\",\"Flood near a walkway\",\"Flash Flood\","
                + "\"Critical\",\"Submitted\",\"Test Zone\",4.50000,101.90000,1,3,";
        long deadline = System.nanoTime()
                + java.util.concurrent.TimeUnit.SECONDS.toNanos(3);
        while (!repo.exportReportsToCsv().contains(expectedRow) && System.nanoTime() < deadline) {
            Thread.sleep(20);
        }
        assertTrue("The Critical report should stay active after three local votes",
                repo.exportReportsToCsv().contains(expectedRow));
    }

    @Test
    public void testSheltersAndCollegesIncludeKk8AndDtc_FR4_1_FR4_2() {
        List<CampusRepository.ShelterInfo> shelters = CampusRepository.getInstance().getCampusShelters();
        assertTrue("Should have at least 6 destinations (shelters + KK8/KK12)", shelters.size() >= 6);

        boolean hasKk8 = false;
        boolean hasDtc = false;
        for (CampusRepository.ShelterInfo s : shelters) {
            if (s.name.contains("KK8")) hasKk8 = true;
            if (s.name.contains("DTC")) hasDtc = true;
        }
        assertTrue("Destinations must include KK8 for FCSIT -> KK8 safe routing", hasKk8);
        assertTrue("Destinations must include DTC primary shelter", hasDtc);
    }

    @Test
    public void testHotspotRankingAndCsvExportSanitization_FR5_1_FR5_2() throws InterruptedException {
        CampusRepository repo = CampusRepository.getInstance();
        // Wait briefly for initial seed thread to finish
        Thread.sleep(150);

        String ranking = repo.generateHotspotRankingText();
        assertNotNull(ranking);
        assertTrue("Hotspot ranking should contain visual bar chart", ranking.contains("█"));
        assertTrue("Hotspot ranking should track total reports", ranking.contains("Total Tracked:"));

        String csv = repo.exportReportsToCsv();
        assertTrue("CSV must start with structured header",
                csv.startsWith("ID,Title,HazardType,Severity,Status,Location,Latitude,Longitude,Upvotes,ResolveVotes,ReporterEmail,Timestamp"));
        assertTrue("CSV must contain seeded report CF-101", csv.contains("CF-101"));
    }
}
