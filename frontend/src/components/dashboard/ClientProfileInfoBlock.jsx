import {
  Briefcase,
  Camera,
  Code2,
  ExternalLink,
  Globe,
  Mail,
  MapPin,
  Phone,
  PlayCircle,
  UserCircle2,
} from 'lucide-react'
import './DeveloperPanels.css'

const SOCIAL_LINKS = [
  { key: 'instagram_url', label: 'Instagram', Icon: Camera },
  { key: 'linkedin_url', label: 'LinkedIn', Icon: Briefcase },
  { key: 'github_url', label: 'GitHub', Icon: Code2 },
  { key: 'portfolio_url', label: 'Portfolio', Icon: Globe },
  { key: 'youtube_url', label: 'YouTube', Icon: PlayCircle },
]

export function ClientProfileInfoBlock({ clientProfile, heading = 'Client Profile Details' }) {
  if (!clientProfile) return null

  const backgroundDisplay = clientProfile.background_occupation
    ? clientProfile.background_occupation === 'Other' && clientProfile.background_other_details
      ? `Other (${clientProfile.background_other_details})`
      : clientProfile.background_occupation
    : 'Not specified'

  const activeSocials = SOCIAL_LINKS.filter((item) => Boolean(clientProfile[item.key]))

  return (
    <div className="client-info-panel" aria-label={heading}>
      <div className="client-info-panel__head">
        <h4 className="client-info-panel__title">
          <UserCircle2 size={16} aria-hidden="true" />
          <span>{heading}</span>
        </h4>
        <span className="dash-role-pill dash-role-pill--sm">Authorized Access</span>
      </div>

      <div className="client-info-grid">
        <div className="client-info-cell">
          <span>Client Username</span>
          <strong>{clientProfile.username || 'Client'}</strong>
        </div>

        <div className="client-info-cell">
          <span>Full Name</span>
          <strong>{clientProfile.full_name || 'Not provided'}</strong>
        </div>

        <div className="client-info-cell">
          <span>Email Address</span>
          {clientProfile.email ? (
            <a href={`mailto:${clientProfile.email}`}>
              <Mail size={12} style={{ verticalAlign: '-1px', marginRight: 4 }} aria-hidden="true" />
              {clientProfile.email}
            </a>
          ) : (
            <strong>Not available</strong>
          )}
        </div>

        <div className="client-info-cell">
          <span>Phone Number</span>
          {clientProfile.phone_number ? (
            <a href={`tel:${clientProfile.phone_number}`}>
              <Phone size={12} style={{ verticalAlign: '-1px', marginRight: 4 }} aria-hidden="true" />
              {clientProfile.phone_number}
            </a>
          ) : (
            <strong>Not provided</strong>
          )}
        </div>

        <div className="client-info-cell">
          <span>Background / Occupation</span>
          <strong>
            <Briefcase size={12} style={{ verticalAlign: '-1px', marginRight: 4 }} aria-hidden="true" />
            {backgroundDisplay}
          </strong>
        </div>

        <div className="client-info-cell">
          <span>Present Residential Address</span>
          <strong>
            <MapPin size={12} style={{ verticalAlign: '-1px', marginRight: 4 }} aria-hidden="true" />
            {clientProfile.residential_address || 'Not provided'}
          </strong>
        </div>
      </div>

      {activeSocials.length > 0 && (
        <div className="client-social-pills" aria-label="Client social and professional links">
          {activeSocials.map((item) => {
            const IconComponent = item.Icon
            return (
              <a
                key={item.key}
                href={clientProfile[item.key]}
                target="_blank"
                rel="noopener noreferrer"
                className="client-social-pill"
              >
                <IconComponent size={13} aria-hidden="true" />
                <span>{item.label}</span>
                <ExternalLink size={11} aria-hidden="true" />
              </a>
            )
          })}
        </div>
      )}
    </div>
  )
}
