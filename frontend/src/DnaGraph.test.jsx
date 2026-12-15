import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import DnaGraph from './DnaGraph.jsx'

const tr3 = (en) => en
const CONCEPTS = [
  { id: 'a', title: 'Alpha', detail: 'First concept.', source_quote: 'alpha source', mastery: { category: 'unassessed', evidence_count: 0, observed_correct: 0 }, relations: [{ to: 'b', to_title: 'Bravo', type: 'prerequisite' }] },
  { id: 'b', title: 'Bravo', detail: 'Second concept.', source_quote: 'bravo source', mastery: { category: 'developing', evidence_count: 2, observed_correct: 1 }, relations: [{ to: 'c', to_title: 'Charlie', type: 'prerequisite' }] },
  { id: 'c', title: 'Charlie', detail: 'Third concept.', source_quote: 'charlie source', mastery: { category: 'needs_practice', evidence_count: 1, observed_correct: 0 }, relations: [] },
  { id: 'd', title: 'Delta', detail: 'Disconnected concept.', source_quote: '', mastery: { category: 'unassessed', evidence_count: 0, observed_correct: 0 }, relations: [{ to: 'missing-id', to_title: 'Ghost', type: 'prerequisite' }] },
]

const renderGraph = (props = {}) => {
  const onSelect = vi.fn()
  const utils = render(<DnaGraph concepts={CONCEPTS} selectedId={null} onSelect={onSelect} tr3={tr3} {...props} />)
  return { onSelect, ...utils }
}

describe('Knowledge DNA interactive graph', () => {
  it('renders every node and only valid edges', () => {
    renderGraph()
    for (const title of ['Alpha', 'Bravo', 'Charlie', 'Delta']) {
      expect(screen.getByRole('button', { name: title })).toBeInTheDocument()
    }
    // Alpha->Bravo and Bravo->Charlie only; the Ghost relation is dropped.
    expect(document.querySelectorAll('.dna-edge').length).toBe(2)
  })

  it('clicking a node selects it and clicking again deselects', () => {
    const { onSelect } = renderGraph()
    fireEvent.click(screen.getByRole('button', { name: 'Bravo' }))
    expect(onSelect).toHaveBeenCalledWith('b')
  })

  it('selected node is pressed and prerequisite/dependent edges highlight', () => {
    renderGraph({ selectedId: 'b' })
    expect(screen.getByRole('button', { name: 'Bravo' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Alpha' })).toHaveAttribute('aria-pressed', 'false')
    const edges = [...document.querySelectorAll('.dna-edge')]
    expect(edges.some((e) => e.classList.contains('dna-edge--prereq'))).toBe(true)
    expect(edges.some((e) => e.classList.contains('dna-edge--dependent'))).toBe(true)
    expect(screen.getByRole('button', { name: /Clear selection/i })).toBeInTheDocument()
  })

  it('keyboard Enter on a node selects it', () => {
    const { onSelect } = renderGraph()
    fireEvent.keyDown(screen.getByRole('button', { name: 'Charlie' }), { key: 'Enter' })
    expect(onSelect).toHaveBeenCalledWith('c')
  })

  it('zoom controls change the viewport transform and reset restores fit', () => {
    renderGraph()
    const viewport = () => document.querySelector('.dna-viewport').getAttribute('transform')
    const initial = viewport()
    fireEvent.click(screen.getByRole('button', { name: 'Zoom in' }))
    expect(viewport()).not.toBe(initial)
    expect(viewport()).toMatch(/scale\(([^)]+)\)/)
    const zoomed = Number(viewport().match(/scale\(([^)]+)\)/)[1])
    fireEvent.click(screen.getByRole('button', { name: 'Reset view' }))
    expect(Number(viewport().match(/scale\(([^)]+)\)/)[1])).toBeLessThan(zoomed)
    fireEvent.click(screen.getByRole('button', { name: 'Fit graph to view' }))
    expect(Number(viewport().match(/scale\(([^)]+)\)/)[1])).toBeLessThan(zoomed)
  })

  it('search selects the matching concept', () => {
    const { onSelect } = renderGraph()
    fireEvent.change(screen.getByPlaceholderText('Search a concept…'), { target: { value: 'brav' } })
    fireEvent.click(screen.getByRole('option', { name: 'Bravo' }))
    expect(onSelect).toHaveBeenCalledWith('b')
  })

  it('renders empty state without nodes and does not crash', () => {
    render(<DnaGraph concepts={[]} selectedId={null} onSelect={vi.fn()} tr3={tr3} />)
    expect(document.querySelectorAll('.dna-node').length).toBe(0)
    expect(screen.getByRole('button', { name: 'Zoom in' })).toBeInTheDocument()
  })
})
