import { config } from "zod";

// The CSP has no 'unsafe-eval'. Zod 4 probes `new Function` to compile faster parsers, and
// the browser reports that probe as a CSP violation even though Zod catches it. Jitless mode
// skips the probe. Import this module for its side effect, before "zod", in every file that
// defines a schema, so the setting is in place before any schema exists.
config({ jitless: true });
