import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import OrvyneGame from './game/OrvyneGame'
import './styles/tokens.css'
import './styles/game.css'
import './styles/lane.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <OrvyneGame />
  </StrictMode>,
)
