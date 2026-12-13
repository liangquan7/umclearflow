package com.um.clearflow;

import static androidx.test.espresso.Espresso.onView;
import static androidx.test.espresso.action.ViewActions.click;
import static androidx.test.espresso.action.ViewActions.closeSoftKeyboard;
import static androidx.test.espresso.action.ViewActions.replaceText;
import static androidx.test.espresso.assertion.ViewAssertions.doesNotExist;
import static androidx.test.espresso.assertion.ViewAssertions.matches;
import static androidx.test.espresso.intent.Intents.intended;
import static androidx.test.espresso.intent.Intents.intending;
import static androidx.test.espresso.intent.matcher.IntentMatchers.hasAction;
import static androidx.test.espresso.intent.matcher.IntentMatchers.hasData;
import static androidx.test.espresso.matcher.RootMatchers.isDialog;
import static androidx.test.espresso.matcher.ViewMatchers.hasErrorText;
import static androidx.test.espresso.matcher.ViewMatchers.isDescendantOfA;
import static androidx.test.espresso.matcher.ViewMatchers.isDisplayed;
import static androidx.test.espresso.matcher.ViewMatchers.isEnabled;
import static androidx.test.espresso.matcher.ViewMatchers.withEffectiveVisibility;
import static androidx.test.espresso.matcher.ViewMatchers.withId;
import static androidx.test.espresso.matcher.ViewMatchers.withText;
import static org.hamcrest.Matchers.allOf;
import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.not;
import static org.hamcrest.Matchers.startsWith;

import android.Manifest;
import android.app.Activity;
import android.app.Instrumentation;
import android.content.Intent;
import android.graphics.Rect;
import android.net.Uri;
import android.os.Build;
import android.view.View;

import androidx.annotation.IdRes;
import androidx.test.espresso.UiController;
import androidx.test.espresso.ViewAction;
import androidx.test.espresso.ViewInteraction;
import androidx.test.espresso.intent.Intents;
import androidx.test.espresso.matcher.ViewMatchers.Visibility;
import androidx.test.ext.junit.rules.ActivityScenarioRule;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.filters.LargeTest;
import androidx.test.rule.GrantPermissionRule;

import org.hamcrest.Matcher;
import org.junit.After;
import org.junit.Before;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.RuleChain;
import org.junit.rules.TestRule;
import org.junit.runner.RunWith;

/**
 * Espresso UI tests for the main user journeys of UM-ClearFlow: tab switching,
 * @siswa.um.edu.my profile validation, hazard report validation and the SOS dialog.
 *
 * <p>Run on an emulator or device with {@code ./gradlew :app:connectedDebugAndroidTest}.
 * No backend is needed: none of these tests depend on a network response.
 */
@RunWith(AndroidJUnit4.class)
@LargeTest
public class MainActivityUiTest {

    private static final String SOS_TITLE = "🚨 UM-ClearFlow Emergency SOS";
    private static final String DOMAIN_ERROR = "❌ Domain Error: Must use an official @siswa.um.edu.my email!";
    private static final String TITLE_ERROR = "Please enter a short hazard title.";

    /** Grant notifications up front so the Android 13+ runtime prompt cannot cover the UI under test. */
    private final GrantPermissionRule permissionRule = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
            ? GrantPermissionRule.grant(Manifest.permission.POST_NOTIFICATIONS)
            : GrantPermissionRule.grant();

    private final ActivityScenarioRule<MainActivity> activityRule =
            new ActivityScenarioRule<>(MainActivity.class);

    @Rule
    public final TestRule rules = RuleChain.outerRule(permissionRule).around(activityRule);

    /** Profile captured before each test, so saving a test profile never overwrites the device's real one. */
    private String[] savedProfile;

    @Before
    public void snapshotProfile() {
        CampusRepository repo = CampusRepository.getInstance();
        savedProfile = new String[]{
                repo.getProfileField("siswa_email", "demo.student@siswa.um.edu.my"),
                repo.getProfileField("student_name", "Ahmad Danial (Demo Student)"),
                repo.getProfileField("matric_id", "S2104921"),
                repo.getProfileField("faculty", ""),
                repo.getProfileField("college", ""),
                repo.getProfileField("emergency_name", "Campus Security / Guardian"),
                repo.getProfileField("emergency_phone", "0379677070"),
                repo.getProfileField("mobility_pref", ""),
        };
    }

    @After
    public void restoreProfile() {
        String[] p = savedProfile;
        CampusRepository.getInstance().saveUserProfile(p[0], p[1], p[2], p[3], p[4], p[5], p[6], p[7]);
    }

    // ------------------------------------------------------------------ tab switching

    @Test
    public void appStartsOnMapTab() {
        onView(withId(R.id.osm_map)).check(matches(isDisplayed()));
        assertOnlyTabVisible(R.id.osm_map);
    }

    @Test
    public void bottomNavigationShowsEachTabAndHidesTheOthers() {
        selectTab(R.id.nav_reports);
        assertOnlyTabVisible(R.id.et_report_title);

        selectTab(R.id.nav_weather_ai);
        assertOnlyTabVisible(R.id.tv_weather_live);

        selectTab(R.id.nav_profile);
        assertOnlyTabVisible(R.id.et_siswa_email);

        selectTab(R.id.nav_map);
        assertOnlyTabVisible(R.id.osm_map);
    }

    @Test
    public void reselectingCurrentTabKeepsItVisible() {
        selectTab(R.id.nav_profile);
        selectTab(R.id.nav_profile);
        assertOnlyTabVisible(R.id.et_siswa_email);
    }

    @Test
    public void halfWrittenReportSurvivesSwitchingTabs() {
        selectTab(R.id.nav_reports);
        scrollIntoView(R.id.et_report_title)
                .perform(replaceText("Flooded walkway near KK12"), closeSoftKeyboard());

        selectTab(R.id.nav_map);
        selectTab(R.id.nav_reports);

        // Fragments are hidden/shown rather than recreated, so the draft is kept.
        onView(withId(R.id.et_report_title)).check(matches(withText("Flooded walkway near KK12")));
    }

    // ------------------------------------------------------------------ @siswa.um.edu.my validation

    @Test
    public void profileRejectsNonUmEmailDomain() {
        assertEmailRejected("ali@gmail.com");
    }

    @Test
    public void profileRejectsUmDomainWithoutSiswa() {
        assertEmailRejected("ali@um.edu.my");
    }

    @Test
    public void profileRejectsLookalikeDomainSuffix() {
        assertEmailRejected("ali@siswa.um.edu.my.evil.com");
    }

    @Test
    public void profileRejectsMalformedEmail() {
        assertEmailRejected("not-an-email");
    }

    @Test
    public void profileRejectsBlankEmail() {
        assertEmailRejected("");
    }

    @Test
    public void profileAcceptsSiswaEmailIgnoringCaseAndSpaces() {
        selectTab(R.id.nav_profile);
        fillProfile("  Ali.Test@SISWA.UM.EDU.MY ", "Ali Test", "S1234567");
        scrollIntoView(R.id.btn_save_profile).perform(click());

        scrollIntoView(R.id.tv_auth_status).check(matches(allOf(
                withText(startsWith("✅ Profile saved")),
                withText(containsString("ali.test@siswa.um.edu.my")),
                withText(containsString("S1234567")))));
    }

    @Test
    public void profileWithValidEmailButMissingNameIsNotSaved() {
        selectTab(R.id.nav_profile);
        fillProfile("ali@siswa.um.edu.my", "", "S1234567");
        scrollIntoView(R.id.btn_save_profile).perform(click());

        // The domain check passes, but the required-field check blocks saving.
        scrollIntoView(R.id.tv_auth_status).check(matches(allOf(
                not(withText(DOMAIN_ERROR)),
                not(withText(startsWith("✅ Profile saved"))))));
    }

    // ------------------------------------------------------------------ report validation

    @Test
    public void reportWithEmptyTitleIsBlockedWithFieldError() {
        selectTab(R.id.nav_reports);
        scrollIntoView(R.id.et_report_title).perform(replaceText(""), closeSoftKeyboard());
        scrollIntoView(R.id.btn_submit_report).perform(click());

        scrollIntoView(R.id.et_report_title).check(matches(hasErrorText(TITLE_ERROR)));
        // Nothing was queued, so the submit button stays usable.
        scrollIntoView(R.id.btn_submit_report).check(matches(isEnabled()));
    }

    @Test
    public void reportWithWhitespaceOnlyTitleIsBlocked() {
        selectTab(R.id.nav_reports);
        scrollIntoView(R.id.et_report_title).perform(replaceText("    "), closeSoftKeyboard());
        scrollIntoView(R.id.btn_submit_report).perform(click());

        scrollIntoView(R.id.et_report_title).check(matches(hasErrorText(TITLE_ERROR)));
    }

    // ------------------------------------------------------------------ SOS dialog

    @Test
    public void sosButtonOpensEmergencyDialogWithAllOptions() {
        onView(withId(R.id.btnTopSos)).perform(click());

        onView(withText(SOS_TITLE)).inRoot(isDialog()).check(matches(isDisplayed()));
        String[] expectedOptions = {
                "Share GPS Fix",
                "Call UM Security Office (" + EmergencyContacts.UM_SECURITY_DISPLAY,
                "Call UM Medical Centre / UMMC (" + EmergencyContacts.UMMC_DISPLAY,
                "Call UM Clinic (" + EmergencyContacts.UM_CLINIC_DISPLAY,
                "Call Malaysia Emergency Services (" + EmergencyContacts.NATIONAL_EMERGENCY + ")",
                "Call My Emergency Contact",
        };
        for (String option : expectedOptions) {
            onView(withText(containsString(option))).inRoot(isDialog()).check(matches(isDisplayed()));
        }
    }

    @Test
    public void sosDialogCancelDismissesIt() {
        onView(withId(R.id.btnTopSos)).perform(click());
        onView(withText("Cancel")).inRoot(isDialog()).perform(click());

        onView(withText(SOS_TITLE)).check(doesNotExist());
        onView(withId(R.id.btnTopSos)).check(matches(isDisplayed()));
    }

    @Test
    public void sosIsReachableFromEveryTab() {
        for (int tab : new int[]{R.id.nav_map, R.id.nav_reports, R.id.nav_weather_ai, R.id.nav_profile}) {
            selectTab(tab);
            onView(withId(R.id.btnTopSos)).perform(click());
            onView(withText(SOS_TITLE)).inRoot(isDialog()).check(matches(isDisplayed()));
            onView(withText("Cancel")).inRoot(isDialog()).perform(click());
        }
    }

    @Test
    public void sosCallUmSecurityOpensDialerWithSecurityNumber() {
        assertSosOptionDials("Call UM Security Office", EmergencyContacts.UM_SECURITY_DIAL);
    }

    @Test
    public void sosCallNationalEmergencyOpensDialerWith999() {
        assertSosOptionDials("Call Malaysia Emergency Services", EmergencyContacts.NATIONAL_EMERGENCY);
    }

    // ------------------------------------------------------------------ helpers

    /** A view that lives only in each tab's fragment, in bottom-navigation order. */
    private static final int[] TAB_ROOT_VIEWS = {
            R.id.osm_map, R.id.et_report_title, R.id.tv_weather_live, R.id.et_siswa_email};

    private static void selectTab(@IdRes int menuItemId) {
        onView(allOf(withId(menuItemId), isDescendantOfA(withId(R.id.bottom_navigation)))).perform(click());
    }

    /** Tabs are hidden/shown fragments, so exactly one tab's content may be effectively visible. */
    private static void assertOnlyTabVisible(@IdRes int visibleViewId) {
        for (int id : TAB_ROOT_VIEWS) {
            Matcher<View> visible = withEffectiveVisibility(Visibility.VISIBLE);
            onView(withId(id)).check(matches(id == visibleViewId ? visible : not(visible)));
        }
    }

    private static void fillProfile(String email, String name, String matric) {
        scrollIntoView(R.id.et_siswa_email).perform(replaceText(email), closeSoftKeyboard());
        scrollIntoView(R.id.et_student_name).perform(replaceText(name), closeSoftKeyboard());
        scrollIntoView(R.id.et_matric_id).perform(replaceText(matric), closeSoftKeyboard());
    }

    private static void assertEmailRejected(String email) {
        selectTab(R.id.nav_profile);
        fillProfile(email, "Ali Test", "S1234567");
        scrollIntoView(R.id.btn_save_profile).perform(click());

        scrollIntoView(R.id.tv_auth_status).check(matches(withText(DOMAIN_ERROR)));
    }

    private static void assertSosOptionDials(String optionText, String expectedNumber) {
        Intents.init();
        try {
            // Stub the dialer so the test never leaves the app or places a call.
            intending(hasAction(Intent.ACTION_DIAL))
                    .respondWith(new Instrumentation.ActivityResult(Activity.RESULT_OK, null));

            onView(withId(R.id.btnTopSos)).perform(click());
            onView(withText(containsString(optionText))).inRoot(isDialog()).perform(click());

            intended(allOf(hasAction(Intent.ACTION_DIAL), hasData(Uri.parse("tel:" + expectedNumber))));
        } finally {
            Intents.release();
        }
    }

    /**
     * Espresso's scrollTo() does not support NestedScrollView (used by the Reports tab), so this asks the
     * view's scrolling parent to bring it on screen. Works for ScrollView and NestedScrollView alike.
     */
    private static ViewInteraction scrollIntoView(@IdRes int id) {
        return onView(withId(id)).perform(new ViewAction() {
            @Override
            public Matcher<View> getConstraints() {
                return withEffectiveVisibility(Visibility.VISIBLE);
            }

            @Override
            public String getDescription() {
                return "scroll view into the visible area of its scrolling parent";
            }

            @Override
            public void perform(UiController uiController, View view) {
                view.requestRectangleOnScreen(new Rect(0, 0, view.getWidth(), view.getHeight()), true);
                uiController.loopMainThreadUntilIdle();
            }
        });
    }
}
