package com.um.clearflow;

import java.util.List;
import java.util.Locale;

final class WeatherZoneRisk {
    private enum Zone {
        PANTAI("Lingkungan Budi / Pantai Gate", 1.45, 15, "pantai", "budi"),
        FCSIT("FCSIT & Central Library Culvert", 1.15, 14, "fcsit", "library"),
        KK12("KK12 Residential Corridor", 1.05, 12, "kk12"),
        DTC("Dewan Tunku Canselor (DTC)", 1.00, 12, "dewan tunku canselor", "dtc"),
        ENGINEERING("Faculty of Engineering", 1.00, 12, "faculty of engineering"),
        KPS("Perdanasiswa Complex (KPS)", 1.00, 12, "perdanasiswa", "kps");

        final String label;
        final double weight;
        final int penalty;
        final String[] aliases;

        Zone(String label, double weight, int penalty, String... aliases) {
            this.label = label;
            this.weight = weight;
            this.penalty = penalty;
            this.aliases = aliases;
        }
    }

    private WeatherZoneRisk() {}

    static String formatMatrix(double currentRain, double next3hRain, int maxProb,
                               List<HazardReport> reports) {
        Zone[] zones = Zone.values();
        int[] active = new int[zones.length];
        int[] history = new int[zones.length];
        if (reports != null) {
            for (HazardReport report : reports) {
                Zone zone = findZone(report.locationName, zones);
                if (zone == null) {
                    continue;
                }
                history[zone.ordinal()]++;
                if (!"Resolved".equalsIgnoreCase(report.status)) {
                    active[zone.ordinal()] += "Critical".equalsIgnoreCase(report.severity) ? 2 : 1;
                }
            }
        }

        double baseRainFactor = currentRain * 2.2 + next3hRain * 1.4 + maxProb * 0.12;
        StringBuilder matrix = new StringBuilder(
                "Illustrative rule-based risk estimate (unvalidated formula: weather forecast × zone weight × history + active reports):");
        for (int i = 0; i < zones.length; i++) {
            Zone zone = zones[i];
            double historyFactor = 1.0 + Math.min(0.40, history[i] * 0.04);
            int score = (int) Math.min(100, Math.round(
                    baseRainFactor * zone.weight * historyFactor + active[i] * zone.penalty));
            matrix.append(String.format(Locale.US, "\n%d. %s (Weight %.2fx, %d past reports): %d/100 [%s]",
                    i + 1, zone.label, zone.weight, history[i], score, levelFromScore(score)));
        }
        return matrix.toString();
    }

    private static Zone findZone(String locationName, Zone[] zones) {
        if (locationName == null) {
            return null;
        }
        String location = locationName.toLowerCase(Locale.ROOT);
        for (Zone zone : zones) {
            for (String alias : zone.aliases) {
                if (location.contains(alias)) {
                    return zone;
                }
            }
        }
        return null;
    }

    private static String levelFromScore(int score) {
        if (score >= 70) return "CRITICAL RISK 🔴";
        if (score >= 40) return "MODERATE RISK 🟠";
        return "LOW RISK 🟢";
    }
}
