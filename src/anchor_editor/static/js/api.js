// api.js — the one place the editor asks for anything, and the seam between
// the tool's two modes.
//
// Every other module calls these five functions and never learns which backend
// answered. That is what lets `main.js`, `graph.js`, `overlay.js` and
// `prefill.js` be the same code whether the corpus lives in a folder on this
// machine or in the visitor's browser:
//
//   file mode   the server owns the corpus folder and writes the anchor files
//   local mode  IndexedDB owns the corpus; only graph drawing and pre-filling
//               are asked of a stateless server
//
// The page picks the mode with a data attribute on <html>; file mode is the
// default, so the original CLI page keeps working untouched.

import * as file from './api/file.js';
import * as local from './api/local.js';

const mode = document.documentElement.dataset.mode === 'local' ? 'local' : 'file';
const backend = mode === 'local' ? local : file;

export const MODE = mode;

export const getSentence = sid => backend.getSentence(sid);
export const getGraphs = sid => backend.getGraphs(sid);
export const save = patch => backend.save(patch);
export const prefill = (sid, source, all = false) => backend.prefill(sid, source, all);
export const getStatus = () => backend.getStatus();
