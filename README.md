# Agro jobs

Every morning this project reads job sites in North Macedonia and Serbia, keeps everything
connected with agriculture, e-mails you what is new and updates a web page with filters.
It runs on GitHub, so your computer can be off.

## Set it up (about 15 minutes)

**1. Repository.** On GitHub create a new **public** repository, for example `agro-jobs`, and put these files in it,
including the hidden `.github` folder. (A private repository needs a paid plan for GitHub Pages.)

**2. Web page.** Settings > Pages > Build and deployment > Source: **GitHub Actions**.

**3. Keys.** Settings > Secrets and variables > Actions > New repository secret:

| Secret | What to put in it |
|---|---|
| `GEMINI_API_KEY` | Your key from Google AI Studio |
| `MAIL_USER` | The Gmail address that sends the e-mail |
| `MAIL_APP_PASSWORD` | A Gmail **app password** (Google Account > Security > 2-Step Verification > App passwords). Not your normal password |
| `MAIL_TO` | Where the daily e-mail goes. For several people, separate addresses with commas: `one@gmail.com, two@gmail.com`. Leave out to use `MAIL_USER` |
| `ALERT_FEEDS` | Optional. Google Alerts feed addresses, separated by commas (step 5) |
| `PROFILE` | Optional. A private description of you, used for the match score |

Never write any of these into a file. Tip: use a separate Gmail account just for this, because the app password
can open the whole mailbox.

**4. First run.** Actions > Daily job search > Run workflow. After that it works by itself: one run every
morning after 05:00 (always sends an e-mail) and a check after 16:00 (sends an e-mail only if something new appeared).
GitHub often starts planned runs hours late, so several are planned and the app uses the first one that works.

**5. LinkedIn, Facebook, Reklama5, Halo Oglasi and the rest of the web.** These do not allow programs to read them,
so the project reads the alerts they send you. Send all of them to the `MAIL_USER` mailbox:

- **LinkedIn:** search "agronomist" in North Macedonia and "agronom" in Serbia, switch on the daily job alert.
- **Facebook:** join the groups you want, set notifications to all posts and switch on e-mail notifications for groups.
- **Reklama5, Halo Oglasi, KupujemProdajem, Infostud, Jooble:** save a search and switch on e-mail alerts, where the site offers them.
- **Google Alerts** (google.com/alerts): create alerts such as `"потребен агроном"`, `"оглас" "земјоделски инженер"`,
  `"potreban agronom"`, `"konkurs" "inženjer poljoprivrede"`. Choose *Deliver to: RSS feed*, copy the feed
  addresses into the `ALERT_FEEDS` secret. This covers sites nobody has listed yet.

## Good to know

- **The page is public.** Search engines are asked to skip it, but anyone with the address can open it.
  Phone numbers and e-mails are removed from ads. Your Saved, Applied and Hidden marks stay in your own browser.
- **Free Gemini tier:** Google may use what is sent to it. The project sends the text of job ads and the profile, never your CV.
  To test one site, use Run workflow and type its id (for example `nsz`).
- Without a Gemini key everything still works, sorted by keywords, but without match scores and without the NSZ weekly PDF.
- **Add or remove a site** in `config.yml`.
- **When a site changes** its design, "Where the ads come from" on the page shows a problem or zero ads, and the e-mail reports errors.
- The project obeys each site's robots.txt, waits 2 seconds between requests, and stops where a site refuses it.

## Try it on your computer

    pip install -r requirements.txt && playwright install chromium
    python -m collector.main --no-email --only kariera,nsz
    python -m http.server -d site
