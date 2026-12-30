import { createApp } from 'vue'

// First, because it sets the order of the CSS layers.
import vuetify from './plugins/vuetify'
import './styles/fonts.css'
import './styles/app.css'
import App from './App.vue'
import router from './router'
import { initAuth } from './composables/useAuth'

void initAuth()

createApp(App).use(vuetify).use(router).mount('#app')
