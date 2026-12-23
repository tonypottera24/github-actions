// Adapter for the single configuration value consumed by upstream cleanup.ts.
import os from "os";
import path from "path";
export const CARGO_HOME = process.env.CARGO_HOME || path.join(os.homedir(), ".cargo");

