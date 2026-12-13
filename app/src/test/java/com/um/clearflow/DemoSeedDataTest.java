package com.um.clearflow;

import org.junit.Test;

import java.util.regex.Pattern;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * Verifies demo seed records store clean landmark names without embedded coordinates,
 * avoiding duplicate "(lat, lon)" text when ReportAdapter formats the location line.
 */
public class DemoSeedDataTest {

    private static final Pattern EMBEDDED_COORDS = Pattern.compile("\\([-\\d.]+,\\s*[-\\d.]+\\)");

    @Test
    public void demoSeedLocationNamesDoNotEmbedCoordinates() throws InterruptedException {
        CampusRepository repo = CampusRepository.getInstance();
        Thread.sleep(150);

        String csv = repo.exportReportsToCsv();
        String[] seedIds = {"CF-101", "CF-102", "CF-103"};
        for (String id : seedIds) {
            String row = findRow(csv, id);
            assertTrue("Expected demo seed " + id + " in CSV export", !row.isEmpty());
            assertFalse("Demo seed " + id + " locationName should not embed raw coordinates: " + row,
                    EMBEDDED_COORDS.matcher(row).find());
        }
    }

    private static String findRow(String csv, String reportId) {
        String prefix = "\"" + reportId + "\",";
        for (String line : csv.split("\n")) {
            if (line.startsWith(prefix)) {
                return line;
            }
        }
        return "";
    }
}
