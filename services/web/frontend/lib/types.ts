/**
 * Shared types (task R11): re-exported verbatim from the BFF package so
 * frontend and BFF cannot drift. The BFF types module is type-only, so
 * this pulls no runtime code into the browser bundle.
 */

export * from "../../bff/src/types";
