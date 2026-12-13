// Flat config authored at scaffold (P1-05). ESLint itself is installed with the
// first app slice that adds dependencies; until then scripts/lint.mjs enforces
// the zero-dependency subset in CI. Pin eslint exact at install time (ADR-0001).
export default [
  { ignores: ['node_modules/**', '.next/**', 'dist/**'] },
  { rules: { 'no-console': 'warn', 'no-unused-vars': 'error' } },
];
