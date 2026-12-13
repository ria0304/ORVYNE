import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import OrvyneGame from './game/OrvyneGame'
import './styles/tokens.css'
import './styles/drawers.css'
import './styles/game.css'
import './styles/fashion.css'
import './styles/lane.css'
import './styles/style.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <OrvyneGame />
  </StrictMode>,
)
