# Q89 Accessibility WCAG 2.2 AA merge gate
Static gate in src/wcag-gate.mjs: image alt, button names, html lang, skip link, focus style,
contrast pairs at 4.5 or better, 44px targets. Critical or serious findings block merge.
Browser CI adds axe-core in Playwright failing on critical and serious, plus manual VoiceOver
and TalkBack passes per release, reduced-motion support, visible focus everywhere.
Verify with counsel: EU Accessibility Act microenterprise position if EU users are served.
