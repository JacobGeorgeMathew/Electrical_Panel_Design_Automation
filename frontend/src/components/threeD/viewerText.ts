// @ts-expect-error Upstream JavaScript package has no TypeScript declarations.
import {configureTextBuilder} from 'troika-three-text';
import viewerLabelFont from 'three/examples/fonts/ttf/kenpixel.ttf?url';

// Release WebKit's CSP rejects blob workers. This supported typesetting mode
// retains Troika's glyph cache without requiring worker/eval permissions or a CDN.
// Labels are stable component identifiers; geometry and exports are unaffected.
configureTextBuilder({defaultFontURL: viewerLabelFont, useWorker: false});

export {viewerLabelFont};
