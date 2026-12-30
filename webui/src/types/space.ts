// Spaces: groups of people and what they share.

/** `read`: the kits reach the person's agents. `manage`: changes the space. */
export type Permission = 'read' | 'manage'

export interface SpaceName {
  /** The short name, part of every address. It never changes. */
  slug: string
  name: string
}

export interface Space extends SpaceName {
  description: string
  accepts_shared_runners: boolean
  /** What the user may do here. */
  permissions: Permission[]
}

/** What the people of a space can change about it. */
export type SpaceChange = Pick<
  Space,
  'name' | 'description' | 'accepts_shared_runners'
>

export interface Member {
  user_id: string
  display_name: string
  permissions: Permission[]
  joined_at: string
}

/** A role of the identity provider that gives permissions in a space. */
export interface LinkedRole {
  role: string
  permissions: Permission[]
}

export interface Invitation {
  id: string
  /** Only managers see it. */
  note: string
  permissions: Permission[]
  expires_at: string
}

export interface NewInvitation extends Invitation {
  /** The secret part of the link, which the server shows only once. */
  token: string
}

/** What an invitation offers, before it is accepted. */
export interface InvitationPreview extends SpaceName {
  description: string
  permissions: Permission[]
  expires_at: string
}
