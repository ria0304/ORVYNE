import type { Look, LookItem, StyleTab } from '../state/types'
import { CapsulePanel } from './CapsulePanel'
import { CostumePanel } from './panels/CostumePanel'
import { DancePanel } from './panels/DancePanel'
import { ForecastPanel } from './panels/ForecastPanel'
import { MagazinePanel } from './panels/MagazinePanel'
import { PassportPanel } from './panels/PassportPanel'
import { PhotoPanel } from './panels/PhotoPanel'
import { ProductionPanel } from './panels/ProductionPanel'
import { SeasonPanel } from './panels/SeasonPanel'
import { ThriftPanel } from './panels/ThriftPanel'

/**
 * Style Daybook hub (R2 A3 split): the tab shell only — each feature panel
 * lives in ./panels/ (Passport, Season, Forecast, Thrift, Magazine, Dance,
 * Costume, Photo) or beside this file (CapsulePanel).
 */

const TABS: { id: StyleTab; label: string; icon: string }[] = [
  { id: 'passport', label: 'Passport', icon: '▣' },
  { id: 'production', label: 'Production', icon: '♻' },
  { id: 'season', label: 'Colour Season', icon: '◐' },
  { id: 'forecast', label: 'Forecast', icon: '☀' },
  { id: 'thrift', label: 'Thrift Market', icon: '♻' },
  { id: 'magazine', label: 'Magazine', icon: '❖' },
  { id: 'dance', label: 'Dance Floor', icon: '♪' },
  { id: 'costume', label: 'Costume', icon: '✦' },
  { id: 'photo', label: 'Photo Match', icon: '◎' },
  { id: 'capsule', label: 'Capsule', icon: '▦' },
]

interface HubProps {
  look: Look | null
  laneDayIndex: number
  laneWeather: string
  laneHour: number
  laneIsNight: boolean
  soundOn: boolean
  tab: StyleTab
  onTabChange: (tab: StyleTab) => void
  onSay: (line: string) => void
  onWearLook: (look: Look) => void
  onFashionChanged?: () => void
}

export function StyleHub(props: HubProps) {
  const { tab, onTabChange } = props
  return (
    <div className="ory-style-hub">
      <div className="ory-style-tabs" role="tablist" aria-label="Style features">
        {TABS.map(item => (
          <button
            key={item.id} type="button" role="tab" aria-selected={tab === item.id}
            className={tab === item.id ? 'active' : ''}
            onClick={() => onTabChange(item.id)}
          >
            <span aria-hidden>{item.icon}</span> {item.label}
          </button>
        ))}
      </div>
      {tab === 'passport' && <PassportPanel onSay={props.onSay} />}
      {tab === 'production' && <ProductionPanel onFashionChanged={props.onFashionChanged} />}
      {tab === 'season' && <SeasonPanel onSay={props.onSay} onWearLook={props.onWearLook} />}
      {tab === 'capsule' && <CapsulePanel onSay={props.onSay} />}
      {tab === 'forecast' && (
        <ForecastPanel look={props.look} dayIndex={props.laneDayIndex} weather={props.laneWeather} onSay={props.onSay} />
      )}
      {tab === 'thrift' && (
        <ThriftPanel dayIndex={props.laneDayIndex} onSay={props.onSay} onFashionChanged={props.onFashionChanged} />
      )}
      {tab === 'magazine' && <MagazinePanel onSay={props.onSay} />}
      {tab === 'dance' && (
        <DancePanel dayIndex={props.laneDayIndex} hour={props.laneHour} isNight={props.laneIsNight}
          soundOn={props.soundOn} onSay={props.onSay} look={props.look} />
      )}
      {tab === 'costume' && <CostumePanel look={props.look} onSay={props.onSay} onFashionChanged={props.onFashionChanged} />}
      {tab === 'photo' && (
        <PhotoPanel onSay={props.onSay} onWearLook={props.onWearLook} onFashionChanged={props.onFashionChanged} />
      )}
    </div>
  )
}

