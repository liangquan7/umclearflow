package com.um.clearflow;

import org.junit.Test;

import java.util.Arrays;
import java.util.Collections;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

public class WeatherZoneRiskTest {
    @Test
    public void countsReportsAtAllSixLandmarks() {
        String matrix = WeatherZoneRisk.formatMatrix(0, 0, 0, Arrays.asList(
                report("Lingkungan Budi (Pantai Gate)", "Medium", "Submitted"),
                report("FCSIT & Central Library", "Medium", "Submitted"),
                report("KK12 Residential College", "Medium", "Submitted"),
                report("Dewan Tunku Canselor (DTC)", "Critical", "Submitted"),
                report("Faculty of Engineering", "Medium", "Resolved"),
                report("Perdanasiswa Complex (KPS)", "Medium", "Submitted"),
                report("Unknown location", "Critical", "Submitted")
        ));

        String[] rows = matrix.split("\n");
        assertEquals(7, rows.length);
        assertTrue(rows[1].contains("Pantai Gate (Weight 1.45x, 1 past reports): 15/100"));
        assertTrue(rows[2].contains("Library Culvert (Weight 1.15x, 1 past reports): 14/100"));
        assertTrue(rows[3].contains("KK12 Residential Corridor (Weight 1.05x, 1 past reports): 12/100"));
        assertTrue(rows[4].contains("(DTC) (Weight 1.00x, 1 past reports): 24/100"));
        assertTrue(rows[5].contains("Faculty of Engineering (Weight 1.00x, 1 past reports): 0/100"));
        assertTrue(rows[6].contains("(KPS) (Weight 1.00x, 1 past reports): 12/100"));
    }

    @Test
    public void resolvedReportAddsHistoryToRainFactor() {
        String matrix = WeatherZoneRisk.formatMatrix(0, 25, 0, Collections.singletonList(
                report("DTC", "Critical", "Resolved")
        ));
        assertTrue(matrix.contains("(DTC) (Weight 1.00x, 1 past reports): 36/100"));
        assertTrue(matrix.contains("(KPS) (Weight 1.00x, 0 past reports): 35/100"));
    }

    @Test
    public void rainScoresAreCappedEvenWithoutReports() {
        String[] rows = WeatherZoneRisk.formatMatrix(50, 50, 100, null).split("\n");
        assertEquals(7, rows.length);
        for (int i = 1; i < rows.length; i++) {
            assertTrue(rows[i].contains("0 past reports): 100/100 [CRITICAL RISK"));
        }
    }

    private static HazardReport report(String location, String severity, String status) {
        return new HazardReport("test", "Test report", "", location, "Blocked Drain",
                severity, status, 0, 0, "", 0, 0, "");
    }
}
