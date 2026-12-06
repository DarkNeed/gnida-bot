"""Scalable seasonal cut-outs, generated entirely from local vector shapes."""
import math


def svg(kind):
    boss=kind.startswith('boss')
    phase=int(kind[-1]) if boss and kind[-1].isdigit() else 1
    defs='<defs><radialGradient id="fruit" cx="30%" cy="20%" r="80%"><stop stop-color="#ffca66"/><stop offset=".55" stop-color="#ef832d"/><stop offset="1" stop-color="#883223"/></radialGradient><linearGradient id="red" x2="0" y2="1"><stop stop-color="#f56f62"/><stop offset="1" stop-color="#942e3e"/></linearGradient></defs>'
    back='<ellipse cx="120" cy="186" rx="92" ry="10" fill="#050d17" opacity=".52"/>'
    if kind=='tree':
        art='<path d="M120 20 165 82h-19l45 59h-27l48 45H28l48-45H49l45-59H75Z" fill="#1b6e5f" stroke="#183b44" stroke-width="4"/><path d="m120 20 43 63-44-17-42 17Zm-26 63 26 18 24-17 43 55-67-21-66 21Zm-18 59 44 19 45-19 41 42-86-9-85 9Z" fill="#d5ebe5" opacity=".86"/><path d="m120 6 5 10 11 2-8 7 2 11-10-5-10 5 2-11-8-7 11-2Z" fill="#ffd484"/><path d="M110 184h20v14h-20Z" fill="#704335"/>'
        art+=''.join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}"/>' for x,y,r,c in ((95,87,5,'#f0aa47'),(141,108,6,'#d65459'),(83,141,5,'#f7c780'),(155,145,6,'#ee825c'),(113,158,6,'#c75c54')))
    elif kind=='crate':
        art='<path d="m29 89 129-20 53 35-135 29Z" fill="#c28b61" stroke="#422627" stroke-width="5"/><path d="m29 89 47 39v63l-47-32Z" fill="#715144" stroke="#422627" stroke-width="5"/><path d="m76 128 135-26v62L76 193Z" fill="#9f6951" stroke="#422627" stroke-width="5"/><path d="m99 124 17-3v62l-17 3Zm74-14 17-4v60l-17 5Z" fill="#5e4142"/><path d="M33 88q24-27 39 5m75-26q14-28 37-4" fill="none" stroke="#e49a4c" stroke-width="8"/><path d="M85 81q35-31 58-12" fill="none" stroke="#eef4e5" stroke-width="7" stroke-linecap="round"/>'
    elif kind=='puddle':
        art='<path d="M30 154q31-35 66-19t48-6q30-19 73 17 17 25-43 37T48 179q-37-7-18-25Z" fill="#527d5a" stroke="#293d3b" stroke-width="4"/><path d="M55 157q12-8 29-6m48 12q15-10 44-9" fill="none" stroke="#b5c76e" stroke-width="4" stroke-linecap="round"/>'
    else:
        color='url(#fruit)' if kind!='rot' else '#9c8244'
        art='<path d="M53 153 36 173l30-2 10-13m106-5 18 20-31-2-9-13" fill="#522d2b" stroke="#3a262a" stroke-width="5" stroke-linecap="round"/>'
        art+=f'<path d="M25 116Q28 64 83 51q40-11 67 0 59 8 65 59 7 53-45 66-59 15-105-4-43-15-40-56Z" fill="{color}" stroke="#552a2f" stroke-width="4"/>'
        if boss and phase>1:
            art+='<path d="M37 114Q53 65 113 52q-32 45-16 117M127 53q56 42 27 121M158 63q51 49 28 92" fill="none" stroke="#ffce83" stroke-width="4" opacity=".79"/><path d="M39 129q22 7 33 2m94-39q15 4 23 15" fill="none" stroke="#ffeab3" stroke-width="3" opacity=".82"/>'
        else:
            art+='<path d="M39 106q8-30 48-39" fill="none" stroke="#fff2bb" opacity=".67" stroke-width="4" stroke-linecap="round"/>'
        for n in range(25 if boss else 15):
            a=n*2.399963; r=27+(n*13)%47
            x=120+math.cos(a)*r*1.17; y=116+math.sin(a)*r*.76
            art+=f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{1+n%3*.32}" fill="#6c3826" opacity=".44"/>'
        if kind=='dash':
            art+='<path d="M18 101h27M7 126h28m-20 21h20" stroke="#ffe3a1" stroke-width="4" stroke-linecap="round"/>'
        if kind=='seeds':
            art+='<path d="m32 102-17-12 11 24Zm177-4 15-16-4 25Zm2 26 19-6-15 18Z" fill="#fde6a2" stroke="#814d36" stroke-width="3"/>'
        if kind=='rot':
            art+='<path d="M161 72q27 15 24 46t-21 22q-23-1-20-23t17-45Z" fill="#536646" opacity=".73"/><path d="M186 155q28-6 20 14t-18-10Z" fill="#859b5b"/>'
        art+='<path d="m70 105 33 10m65-9-32 9" stroke="#542630" stroke-width="8" stroke-linecap="round"/><path d="M96 132q23 10 49-2-8 26-29 24-16 0-20-22Z" fill="#50232a"/><path d="M101 134q20 7 39-2l-10 10-22 1Z" fill="#ffeecc"/>'
        if boss or kind=='dash':
            if phase==3:
                art+='<path d="M82 65 90 37l18 13 16-32 12 31 19-18 7 31Z" fill="#f6b257" stroke="#68372e" stroke-width="3"/><path d="M117 37l8-14 7 18-7 9Z" fill="#ee6f59"/>'
            else:
                art+='<path d="M72 67q13-28 29-40 24-19 63-11l-17 21 13 24Z" fill="url(#red)" stroke="#682b37" stroke-width="4"/><path d="M73 61q29-13 86-6l6 13q-44-2-83 7Z" fill="#efe9dc" stroke="#c3c5bf" stroke-width="2"/><circle cx="165" cy="16" r="12" fill="#f6efe3"/>'
                if boss and phase==2:
                    art+='<path d="M82 54q8-20 22-32l19-12 18 16-12 17 6 12Z" fill="#255c5d" stroke="#173a42" stroke-width="3"/><path d="m88 49 53-5 7 11-59 7Z" fill="#f2e9d9"/>'
        else:
            art+='<path d="M110 53Q124 30 156 33q-9 21-43 23Z" fill="#537858" stroke="#344a3c" stroke-width="4"/>'
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 204">'+defs+back+art+'</svg>'
