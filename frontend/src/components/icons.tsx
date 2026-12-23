// Small line icons (24px grid, currentColor). Inline so they need no request
// and render the same everywhere — the emoji they replace differed per device
// and showed as empty boxes where no emoji font is installed.
import type { ReactNode } from "react";

function Icon({ size = 22, children }: { size?: number; children: ReactNode }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {children}
    </svg>
  );
}

type P = { size?: number };

/** Horseshoe — the Races tab. */
export const RacesIcon = ({ size }: P) => (
  <Icon size={size}>
    <path d="M6 20.5H8.8V18.6C7.4 16.6 6.6 14 6.6 11.4C6.6 7.6 8.9 5.6 12 5.6S17.4 7.6 17.4 11.4C17.4 14 16.6 16.6 15.2 18.6V20.5H18V19.2C19.7 17 20.6 14.2 20.6 11.2C20.6 6 17 2.8 12 2.8S3.4 6 3.4 11.2C3.4 14.2 4.3 17 6 19.2Z" />
  </Icon>
);
export const TicketIcon = ({ size }: P) => (
  <Icon size={size}>
    <path d="M3 7.5C3 6.7 3.7 6 4.5 6h15c.8 0 1.5.7 1.5 1.5V10a2 2 0 0 0 0 4v2.500c0 .8-.7 1.500-1.500 1.500h-15C3.700 18 3 17.300 3 16.500V14a2 2 0 0 0 0-4Z" />
    <path d="M14.500 9v1M14.500 14v1" />
  </Icon>
);
export const FriendsIcon = ({ size }: P) => (
  <Icon size={size}>
    <circle cx="9" cy="8" r="3.250" />
    <path d="M3 19.500c0-3.200 2.700-5.250 6-5.250s6 2.050 6 5.250" />
    <path d="M15.500 5.100a3.250 3.250 0 0 1 0 5.800M17.500 14.700c2.100.7 3.500 2.400 3.500 4.800" />
  </Icon>
);
export const BookIcon = ({ size }: P) => (
  <Icon size={size}>
    <path d="M12 6.500C10.200 5.100 7.500 4.500 4 4.500v13.500c3.500 0 6.200.6 8 2 1.800-1.400 4.500-2 8-2V4.500c-3.500 0-6.200.6-8 2ZM12 6.500V20" />
  </Icon>
);
export const BellIcon = ({ size }: P) => (
  <Icon size={size}>
    <path d="M6 10a6 6 0 0 1 12 0c0 5 2 6.500 2 6.500H4S6 15 6 10ZM10 19.500a2.200 2.200 0 0 0 4 0" />
  </Icon>
);
/** Winner's rosette — congratulations. */
export const RosetteIcon = ({ size }: P) => (
  <Icon size={size}>
    <circle cx="12" cy="9" r="5.500" />
    <circle cx="12" cy="9" r="1.750" />
    <path d="M8.500 13.500 6.500 21l3.300-1.700L12 21.500l2.200-2.200 3.300 1.700-2-7.500" />
  </Icon>
);
export const CommentIcon = ({ size }: P) => (
  <Icon size={size}>
    <path d="M4 5h16v11.500h-8.500L7 20.500v-4H4Z" />
  </Icon>
);
export const EditIcon = ({ size }: P) => (
  <Icon size={size}>
    <path d="M4 20h4L19 9l-4-4L4 16ZM13 7l4 4" />
  </Icon>
);
export const CloseIcon = ({ size }: P) => (
  <Icon size={size}>
    <path d="M6 6l12 12M18 6 6 18" />
  </Icon>
);
