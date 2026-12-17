# Public introduction and returning users

New visitors to `/` see a short product introduction with prominent Sign in, Request a demo, and Features & pricing links. Signed-in organization users retain the existing work queue at `/`; login continues to use the existing role-specific destinations. Display-account restrictions and TV pairing routes are unchanged.

Visiting `/login` or `/developer/login`, or using an authenticated page, sets `pr_returning=1`, a one-year HttpOnly, SameSite=Lax preference cookie (Secure when HTTPS cookies are configured). This boolean contains no account details or credentials. It only sends signed-out returning browsers from `/` to `/login`. It never grants access. Logout leaves this preference in place.

Existing browsers with saved `productionrunner.sign-in-preferences` are recognized by a small same-origin script before the introduction is rendered and go directly to `/login`. Their existing saved organization, username and method continue to be populated by the unchanged sign-in script. No PIN or password is saved by this feature. Browsers with cleared storage or private browsing cannot be recognized and have the prominent Sign in link. Direct `/login` always works, including without JavaScript.

The introduction remains explicitly accessible at `/about-productionrunner`, linked discreetly from sign-in. Work-queue URLs with query parameters continue to send anonymous users to login. Protected traveler, reporting, station and TV routes retain their authentication checks; they do not route through marketing.

Demo and product details link to https://melkentech.com/productionrunner, maintaining one sales/pricing source. No popups or marketing overlays are added to operational pages.
