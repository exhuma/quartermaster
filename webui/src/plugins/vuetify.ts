// Vuetify instance and theme. All colours and font families in the app come
// from here; components never hold colour literals or font-family rules.
//
// The values are the tokens of exhuma/michel-albert-design (design/tokens.json):
// warm neutrals, one teal accent, flat surfaces with hairline borders.

import 'vuetify/styles'
import '@mdi/font/css/materialdesignicons.css'

import { createVuetify } from 'vuetify'

import { storedThemeMode } from '@/composables/useThemeMode'

const variables = {
  'border-opacity': 1,
  'high-emphasis-opacity': 1,
  'medium-emphasis-opacity': 0.72,
  'font-body': "'Source Sans 3', 'Segoe UI', sans-serif",
  'font-heading': "'Source Sans 3', 'Segoe UI', sans-serif",
  'font-mono': "'Source Code Pro', ui-monospace, monospace",
}

export default createVuetify({
  theme: {
    defaultTheme: storedThemeMode(),
    themes: {
      dark: {
        dark: true,
        colors: {
          background: '#1c1916',
          'on-background': '#ece6dd',
          surface: '#24201c',
          'on-surface': '#ece6dd',
          'surface-variant': '#2e2924',
          'on-surface-variant': '#ece6dd',
          primary: '#4fb3a9',
          'on-primary': '#10201e',
          secondary: '#a89f93',
          outline: '#7a7065',
          info: '#4fb3a9',
          success: '#8fb573',
          warning: '#e0a83c',
          error: '#e8806a',
          'chart-1': '#12a398',
          'chart-2': '#c98a1b',
          'chart-3': '#7d8fe0',
          'chart-4': '#d9664c',
        },
        variables: { ...variables, 'border-color': '#3d3731' },
      },
      light: {
        dark: false,
        colors: {
          background: '#f6f2ec',
          'on-background': '#231e19',
          surface: '#fffdf9',
          'on-surface': '#231e19',
          'surface-variant': '#ebe5dc',
          'on-surface-variant': '#231e19',
          primary: '#0f6e68',
          'on-primary': '#ffffff',
          secondary: '#5e554b',
          outline: '#8a7f72',
          info: '#0f6e68',
          success: '#3d6b2a',
          warning: '#8a5a00',
          error: '#a63a24',
          'chart-1': '#008f86',
          'chart-2': '#a86c08',
          'chart-3': '#5b6fc0',
          'chart-4': '#a63a24',
        },
        variables: { ...variables, 'border-color': '#d9d0c3' },
      },
    },
  },
  defaults: {
    global: { density: 'compact', ripple: false },
    VAlert: { variant: 'tonal' },
    VAutocomplete: { variant: 'outlined', hideDetails: 'auto' },
    VAppBar: { density: 'default' },
    VBtn: { variant: 'text', elevation: 0, height: 32 },
    VCard: { rounded: 'sm', elevation: 0 },
    VCheckbox: { color: 'primary', hideDetails: 'auto' },
    VDataTable: { itemsPerPage: -1, hideDefaultFooter: true },
    VDialog: { maxWidth: 640 },
    VList: { density: 'compact', bgColor: 'transparent' },
    // In a menu the list is the surface: it must hide the page behind it.
    VMenu: { VList: { bgColor: 'surface' } },
    VRadioGroup: { color: 'primary', hideDetails: 'auto' },
    VSelect: { variant: 'outlined', hideDetails: 'auto' },
    VCombobox: { variant: 'outlined', hideDetails: 'auto' },
    VTextField: { variant: 'outlined', hideDetails: 'auto' },
    VTextarea: { variant: 'outlined', hideDetails: 'auto' },
  },
})
