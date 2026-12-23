import { cleanup, fireEvent, render } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { MockApi } from './api'
import { matches, visions } from './commands'
import { estimate } from './estimate'
import Vision from './Vision'

afterEach(cleanup)

it('estime les heures et valorise en centimes sans additionner les taux',()=>{
  expect(estimate(['100','5','30','1200','300'])).toEqual({hours:100,gross:300000,cost:150000,net:150000,roi:100})
  expect(estimate(['1','2,50','3,01','0','0'])).toMatchObject({hours:.5,gross:151,cost:0,net:151,roi:null})
  expect(estimate(['0','10','30','300','100'])).toMatchObject({net:-40000,roi:-100})
})
it('refuse hypothèses absentes, négatives ou hors précision',()=>{
  for(const v of ['','-1','1.005','NaN','1e8','10000000'])expect(estimate(['50',v,'20','0','0'])).toBeNull()
  expect(estimate(['1.5','5','20','0','0'])).toBeNull()
  expect(estimate([])).toBeNull()
})
it('filtre les commandes sans tenir compte des accents ou de l’ordre des mots',()=>{
  const choices=visions.map(([key,label])=>[key,label] as const)
  expect(matches(choices,'souverainete CONFID')[0][0]).toBe('confidentialite')
  expect(matches(choices,'absent')).toEqual([])
  expect(matches(choices,'')).toHaveLength(8)
})
async function renderPage(key:string){
  const data=await new MockApi().portfolio()
  return render(<MemoryRouter initialEntries={['/vision/'+key]}>
    <Routes><Route path="/vision/:page" element={<Vision data={data} role="Analyste"
      proposals={[]} edits={{}} setEdits={vi.fn()} setProposals={vi.fn()}/>}/></Routes>
  </MemoryRouter>)
}
for(const [key,title] of visions)it('identifie la maquette '+key,async()=>{
  const view=await renderPage(key)
  expect(view.getByRole('heading',{level:1}).textContent).toBe(title)
  expect(view.getByText('VISION — non implémenté')).toBeTruthy()
})
it('renvoie vers l’écran réel quand la maquette a été construite',async()=>{
  const data=await new MockApi().portfolio()
  const view=render(<MemoryRouter initialEntries={['/vision/contrat']}><Routes><Route path="/vision/:page"
    element={<Vision data={data} role="Analyste" proposals={[]} edits={{}} setEdits={vi.fn()} setProposals={vi.fn()}
      built={{contrat:['/questions','Questions au contrat']}}/>}/></Routes></MemoryRouter>)
  expect(view.getByRole('link',{name:'Questions au contrat'}).getAttribute('href')).toBe('/questions')
  expect(view.queryByText('VISION — non implémenté')).toBeNull()
})
it('limite les pièces aux PDF sans doublons',async()=>{
  const page=await renderPage('import')
  const drop=page.container.querySelector('.dropzone')!
  const send=(name:string)=>fireEvent.drop(drop,{dataTransfer:{files:[new File([],name)]}})
  send('autre.csv')
  expect(page.getByRole('alert').textContent).toContain('PDF')
  send('facture.PDF'); send('facture.PDF')
  expect(page.getByRole('alert').textContent).toContain('déjà')
  expect(page.getByRole('status').textContent).toBe('1 / 4')
  fireEvent.click(page.getByText('Charger les quatre exemples'))
  send('autre.pdf')
  expect(page.getByRole('status').textContent).toBe('4 / 4')
})
it('n’invente aucune clause pour une question sans correspondance',async()=>{
  const page=await renderPage('contrat')
  const question=page.getByLabelText('Question sur le contrat')
  fireEvent.change(question,{target:{value:'Quelle juridiction ?'}})
  fireEvent.click(page.getByText('Interroger'))
  expect(page.getByText(/Aucun extrait correspondant/)).toBeTruthy()
  expect(page.container.querySelectorAll('blockquote')).toHaveLength(0)
})
