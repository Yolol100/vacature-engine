import re
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


class ScheduleRecoveryTests(unittest.TestCase):
    def test_re_registered_cron_exactly_half_hour_and_off_peak(self):
        w=(ROOT/".github/workflows/vacature-public-browser-30m.yml").read_text(encoding="utf8")
        crons=re.findall(r"^\s+- cron: '([^']+)'",w,re.M)
        self.assertEqual(crons,["14 * * * *","44 * * * *"])
        self.assertIn('"$RADAR_TRIGGER_CRON" == "14 * * * *"',w)
        self.assertIn('10#$hour % 4 == 0',w)
        self.assertIn('concurrency:',w)
        self.assertIn('cancel-in-progress: false',w)

    def test_watchdog_is_user_scoped_and_no_embedded_api_tokens(self):
        w=(ROOT/"automation/windows-fallback/Watchdog.ps1").read_text(encoding="utf8")
        self.assertIn("WebactueelVacatureRadarGithubWatchdog",w)
        self.assertIn("Get-Command 'gh.exe'",w)
        self.assertIn("gh api",w.replace('& $gh api','gh api'))
        self.assertIn("-f mode=full",w)
        self.assertIn("SKIP_ACTIVE",w)
        self.assertIn("SKIP_RECENT_PUBLICATION",w)
        self.assertIn("contents/latest.json?ref=radar-public-data",w)
        self.assertNotIn("SKIP_RECENT_SUCCESS",w)
        self.assertIn("BLOCKED_GH_MISSING",w)
        self.assertIn("$VerifyOnly",w)
        self.assertIn("GH_PROMPT_DISABLED",w)
        for forbidden in ("ghp_","gho_","sk-proj-","password=","gh auth login",
                          "SERPAPI_API_KEY","Start-Process -Verb RunAs","SubmitApplication"):
            self.assertNotIn(forbidden,w)

    def test_task_install_is_safe_and_reversible(self):
        i=(ROOT/"automation/windows-fallback/Install-Watchdog.ps1").read_text(encoding="utf8")
        self.assertIn("New-ScheduledTaskTrigger -Once",i)
        self.assertIn("-RepetitionInterval (New-TimeSpan -Minutes 30)",i)
        self.assertIn("-LogonType Interactive -RunLevel Limited",i)
        self.assertIn("Get-FileHash",i)
        self.assertIn("param([switch]$Upgrade)",i)
        self.assertIn("ROLLBACK_BACKUP=",i)
        self.assertIn("Existing authorized task has different code",i)
        self.assertIn("Get-ScheduledTask",i)
        self.assertIn("Register-ScheduledTask",i)
        self.assertIn("Webactueel Vacature Radar GitHub Fallback",i)

    def test_no_credentials_or_applicant_data_in_cron(self):
        w=(ROOT/".github/workflows/vacature-public-browser-30m.yml").read_text(encoding="utf8")
        self.assertIn("radar-public-data",w)
        self.assertIn("github.ref == 'refs/heads/main'",w)
        self.assertNotIn("CandidateEvidence",w)
        self.assertNotIn("submit_application",w)
        self.assertEqual(w.count("secrets."),1)


if __name__=="__main__":
    unittest.main()
