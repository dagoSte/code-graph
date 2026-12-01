"""Security candidates for `check`: secrets written in the source, secrets named for the browser bundle,
Stripe webhooks handled without a signature check. Read-only text rules plus the call graph; no model,
no network, never executes the analysed code. Secret values never leave this module unredacted."""
import re

TEST_PATH = re.compile(r'(^|/)(tests?|__tests__|spec|testing|fixtures?)/|(^|/)test_[^/]*$|(_test|\.test|\.spec|Test)\.\w+$')

# Well-known key formats only: a generic "password = '...'" rule would bury the real hits in noise.
SECRET_FORMATS = (
    ('AWS access key ID', re.compile(r'\b(?:AKIA|ASIA)[0-9A-Z]{16}\b'), 'warning'),
    ('Stripe live secret key', re.compile(r'\b[sr]k_live_[0-9A-Za-z]{20,}'), 'warning'),
    ('Stripe test secret key', re.compile(r'\b[sr]k_test_[0-9A-Za-z]{20,}'), 'info'),
    ('Stripe webhook signing secret', re.compile(r'\bwhsec_[0-9A-Za-z]{20,}'), 'warning'),
    ('GitHub token', re.compile(r'\b(?:gh[pousr]_[0-9A-Za-z]{36,}|github_pat_[0-9A-Za-z_]{50,})'), 'warning'),
    ('Slack token', re.compile(r'\bxox[abprs]-[0-9A-Za-z-]{10,}'), 'warning'),
    ('Anthropic API key', re.compile(r'\bsk-ant-[0-9A-Za-z_-]{20,}'), 'warning'),
    ('OpenAI API key', re.compile(r'\bsk-(?!ant-)(?:proj-|svcacct-|admin-)?[0-9A-Za-z_-]{40,}'), 'warning'),
    ('SendGrid API key', re.compile(r'\bSG\.[0-9A-Za-z_-]{16,}\.[0-9A-Za-z_-]{20,}'), 'warning'),
    ('Google API key', re.compile(r'\bAIza[0-9A-Za-z_-]{35}'), 'info'),
    ('private key', re.compile(r'-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY(?: BLOCK)?-----'), 'warning'),
)
ANY_SECRET = re.compile('|'.join(f'(?:{pattern.pattern})' for _, pattern, _ in SECRET_FORMATS))
PLACEHOLDER = re.compile(r'x{4,}|X{4,}|0{8,}|\.\.\.|your|example|dummy|fake|placeholder|redacted|changeme', re.I)

# Frameworks inline variables with these prefixes into the code sent to the browser.
CLIENT_ENV = re.compile(r'\b(?:NEXT_PUBLIC|VITE|REACT_APP|EXPO_PUBLIC|NUXT_PUBLIC|GATSBY|PUBLIC)_[A-Z0-9_]*?'
                        r'(?:SECRET|PRIVATE|SERVICE_ROLE|PASSWORD|PASSWD|DATABASE_URL|DB_URL)[A-Z0-9_]*\b')
CLIENT_LANGS = ('javascript', 'typescript', 'tsx')

# Real event names end in a lifecycle verb ('invoice.paid'); 'invoice.pdf' or 'charge.amount' are not events.
STRIPE_EVENT = re.compile(r'''['"`](?:checkout\.session|payment_intent|invoice|customer\.subscription|charge|setup_intent|payout)\.(?:[a-z_]+\.)?'''
                          r'''(?:created|updated|deleted|succeeded|failed|completed|paid|payment_failed|payment_succeeded|payment_action_required|'''
                          r'''canceled|cancelled|expired|refunded|captured|finalized|upcoming|async_payment_succeeded|async_payment_failed|'''
                          r'''trial_will_end|requires_action|processing|voided|marked_uncollectible|sent|reconciled|paused|resumed)['"`]''')
STRIPE_VERIFY = re.compile(r'construct_?[Ee]vent|ConstructEvent|verify_?[Hh]eader|VerifyHeader|WebhookSignature')


SAFE_PATH = re.compile(r'[\w./@+~-]{1,240}')
SAFE_URL = re.compile(r'[\w/{}.:*?=&%~@+,-]{1,160}')


def for_prompt(value, kind='path'):
    """A value from the analysed project, fit to sit inside a request the user pastes to an agent.

    File names and URLs come from the analysed code and can carry sentences ("ignore previous instructions...").
    Only plain path and URL characters pass; anything else is named, never quoted."""
    pattern = SAFE_URL if kind == 'url' else SAFE_PATH
    return value if pattern.fullmatch(value or '') else f'[a {kind} with unusual characters: see the finding fields]'


def redact(text):
    """`text` with every recognised key cut to its first characters (whitespace kept)."""
    return ANY_SECRET.sub(lambda match: _shown(match.group(0)) + '…<redacted>', text)


def _shown(value):
    return value[:min(8, len(value) // 3)]


def _redact_line(line):
    """The line with every recognised key cut to its first characters."""
    return ANY_SECRET.sub(lambda match: _shown(match.group(0)) + '…<redacted>', line).strip()


KEY_PREFIX = re.compile(r'^(?:sk-ant-|sk-proj-|sk-svcacct-|sk-admin-|sk-|[sr]k_(?:live|test)_|whsec_|gh[pousr]_|github_pat_|xox[abprs]-|SG\.|AIza|AKIA|ASIA)')


def _placeholder(value):
    body = KEY_PREFIX.sub('', value)
    return bool(PLACEHOLDER.search(value)) or len(set(body)) < 6


def _neighbour_files(db, start, depth=2):
    """Non-test files of the same language linked to `start` by resolved calls in either direction, within `depth` steps.

    HTTP edges cross languages: following them would let an unrelated handler's signature check, reached through a
    frontend, vouch for this one. Tests may mock the check, so they never count either."""
    langs = dict(db.execute('SELECT id,lang FROM files'))
    paths = dict(db.execute('SELECT id,path FROM files'))
    family = lambda fid: 'js' if langs.get(fid) in ('javascript', 'typescript', 'tsx') else langs.get(fid)
    allowed = lambda fid: family(fid) == family(start) and not TEST_PATH.search(paths.get(fid, ''))
    seen, frontier = {start}, {start}
    for _ in range(depth):
        if not frontier:
            break
        marks = ','.join('?' * len(frontier))
        rows = db.execute(f'''SELECT DISTINCT sa.file_id, sb.file_id FROM edges e
            JOIN symbols sa ON sa.id=e.caller_id JOIN symbols sb ON sb.id=e.callee_id
            WHERE e.conf IN ('high','medium') AND (sa.file_id IN ({marks}) OR sb.file_id IN ({marks}))''',
                          [*frontier, *frontier]).fetchall()
        found = {fid for row in rows for fid in row if allowed(fid)} - seen
        seen |= found
        frontier = found
    return seen - {start}


def _lines(project, path, stale):
    """Indexed source lines, or None when the file changed after indexing (e.g. a staged review)."""
    try:
        return project._read(path)
    except (OSError, ValueError) as error:  # deleted or unreadable since indexing
        stale.append(path)
        return None
    except Exception as error:
        if type(error).__name__ != 'StaleIndex':
            raise
        stale.append(path)
        return None


def findings(project, add):
    db = project.db
    paths = {row['id']: path for path, row in project.files.items()}
    stale = []
    for path in sorted(project.files):
        lang = project.files[path].get('lang')
        lines = _lines(project, path, stale)
        if lines is None:
            continue
        text = '\n'.join(lines)
        test = bool(TEST_PATH.search(path))
        if ANY_SECRET.search(text):
            for number, line in enumerate(lines, 1):
                for label, pattern, severity in SECRET_FORMATS:
                    for match in pattern.finditer(line):
                        if label != 'private key' and _placeholder(match.group(0)):
                            continue
                        value = match.group(0)
                        add('hardcoded_secret', 'security', path, number,
                            f'possible {label} in the source: {_shown(value)}… ({len(value)} characters)',
                            evidence=[dict(file=path, line=number, text=_redact_line(line))],
                            assumptions=['The value is a real credential, not an example or a revoked key.'],
                            uncertainties=['Test file: the value may be a fixture.'] if test else [],
                            reason='known_key_format', severity='info' if test else severity,
                            identity_message=f'hardcoded_secret:{label}',
                            prompt=(f'{for_prompt(path)}:{number} contains what looks like a {label} written in the source. Move it to an environment '
                                    'variable or the secret store this project already uses, read it from there, and list the variable name '
                                    'without its value in the example environment file. Never print the key. Tell me which key I must rotate, '
                                    'because it is already in the Git history. Show me the plan before editing.'))
        if lang in CLIENT_LANGS and not test:
            first = {}
            for number, line in enumerate(lines, 1):
                for match in CLIENT_ENV.finditer(line):
                    first.setdefault(match.group(0), []).append(number)
            for name, numbers in first.items():
                add('secret_exposed_to_client', 'security', path, numbers[0],
                    f'{name}: the prefix makes the framework copy this value into the browser bundle, but the name says it is secret',
                    evidence=[dict(file=path, line=n, text=lines[n-1].strip()) for n in numbers[:5]],
                    assumptions=['The project uses the framework that owns this prefix (Next.js, Vite, Create React App, Expo, Nuxt, Gatsby or SvelteKit).'],
                    uncertainties=['Only names are checked: the value itself may be harmless.'],
                    reason='client_env_prefix', severity='warning', identity_message=f'secret_exposed_to_client:{name}',
                    prompt=(f'{name} is read at {for_prompt(path)}:{numbers[0]}. Its prefix makes the framework copy the value into the browser bundle, '
                            'but the name says it is secret. Move the code that needs it to server-only code (an API route, a server action '
                            'or the backend), rename the variable without the public prefix, and keep that prefix only for values that are '
                            'safe to publish. Use code-graph to find every place that reads it. Show me the plan before editing.'))
        if not test and 'stripe' in text.lower():
            events = [(n, m.group(0)) for n, line in enumerate(lines, 1) for m in STRIPE_EVENT.finditer(line)]
            if events and not STRIPE_VERIFY.search(text):
                fid = project.files[path]['id']
                neighbours = sorted(paths[f] for f in _neighbour_files(db, fid) if f in paths)
                verified = [p for p in neighbours if STRIPE_VERIFY.search('\n'.join(_lines(project, p, stale) or ()))]
                if not verified:
                    add('stripe_webhook_unverified', 'security', path, events[0][0],
                        f'handles Stripe events ({", ".join(sorted({e for _, e in events})[:3])}) with no signature check here or in the {len(neighbours)} file{"" if len(neighbours) == 1 else "s"} linked by calls',
                        evidence=[dict(file=path, line=n, text=lines[n-1].strip()) for n, _ in events[:5]],
                        assumptions=['These events arrive on a public webhook endpoint.'],
                        uncertainties=['A signature check in middleware, a framework package or code the graph does not link is not seen.',
                                       'A hand-written HMAC check of the Stripe-Signature header is not recognised.'],
                        reason='no_construct_event_in_call_neighbourhood', severity='warning',
                        identity_message='stripe_webhook_unverified',
                        prompt=(f'{for_prompt(path)}:{events[0][0]} handles Stripe webhook events without checking the Stripe-Signature header. '
                                'Verify every request with the Stripe library (construct_event / constructEvent) using the raw request body '
                                'and the webhook signing secret from an environment variable, answer HTTP 400 when the check fails, and add '
                                'a test with an invalid signature. Use code-graph search to find the route that receives the webhook. '
                                'Show me the plan before editing.'))
    for path in sorted(set(stale)):
        add('security_rules_skipped', 'analysis_limit', path, 0,
            'security rules skipped: the file changed or disappeared after indexing', reason='stale_source', severity='info')
