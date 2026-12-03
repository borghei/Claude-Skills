// Tracking loads only after the visitor opts in.
function onConsentGranted() {
  gtag('config', 'G-EXAMPLE', { anonymize_ip: true });
}
