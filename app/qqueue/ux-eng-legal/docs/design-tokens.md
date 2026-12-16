# Q88 Design tokens
Decision B now: CSS variables from one token source (src/tokens.mjs, tokens.css, tokens.dtcg.json).
DTCG JSON is kept canonical so Style Dictionary and Figma variables can be added one-way later
when a designer workflow is active. 44px touch target and diacritic-safe font stack are tokens.
Same tokens in Telegram copy and email templates. Component catalogue: admin-ui screens act as
the local catalogue with states; visual regression joins CI at Q103.
