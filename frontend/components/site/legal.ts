import legal from "./legal.json";

/** Who runs AdxLead, used by every legal page and by the Flask /privacy page (salesagent reads the same file).
 *  The owner fills the [placeholders] in legal.json once. `version` is what signup records as accepted. */
export const LEGAL = legal;
export const updatedLine = `Last updated ${LEGAL.updated}.`;
