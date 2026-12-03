import { defineConfig } from 'vite'
const api = 'http://127.0.0.1:8000'
export default defineConfig({server:{proxy:{'/session':api,'/cases':api,'/inbox':api,'/imports':api,'/demo':api,'/proposals':api}}})
