"""Deterministic model tests; no X server, filesystem writes only under project."""
import math
import random
import unittest
from dataclasses import replace
from unittest.mock import patch
import numpy as np
from snowdesktop.snow import (SnowWorld, STEP, HAT_SNOW_CAP, HAT_SNOW_EDGE_CAP, Flake,
                              WINDOW_SLUMP_SIZE_RANGES, WINDOW_SLUMP_SPREAD,
                              WINDOW_SLUMP_SCATTER, WINDOW_SLUMP_VX)
from snowdesktop.window_tracker import WindowInfo
from snowdesktop.decorations import Scene


class PhysicsTests(unittest.TestCase):
    def setUp(self):
        random.seed(7)
        self.world=SnowWorld(1000,800)

    def mass(self):
        return sum(float(l.heights.sum()*STEP) for l in self.world.ledges.values())+sum(f.mass for f in self.world.flakes)

    def hat(self, kind='tophat', angle=0, scale=1):
        scene=Scene(); item=scene.add(kind,500,300,scale)
        item.set_angle(angle)
        self.world.sync([],.05,scene.ledges())
        return scene,item,self.world.ledges['deco:'+item.id]

    def test_hat_crowns_follow_fabric_geometry(self):
        _,item,ledge=self.hat()
        self.assertAlmostEqual(ledge.width,56)
        np.testing.assert_allclose(ledge.base,item.y-44)
        self.assertAlmostEqual(ledge.x,item.x-28)
        _,item,ledge=self.hat('beanie')
        xs=ledge.x+np.minimum(np.arange(len(ledge.base))*STEP,ledge.width)-item.x
        dome=item.y-4.5-32.5*np.sqrt(1-(xs/33)**2)
        np.testing.assert_allclose(ledge.base,dome,atol=.002)
        self.assertAlmostEqual(float(ledge.base.min()),item.y-37,delta=.2)
        self.assertGreater(np.ptp(ledge.base),10)
        _,item,ledge=self.hat('santa')
        t=np.linspace(0,1,4001); u=1-t
        x=-32*u**3-78*u*u*t+33*u*t*t+40*t**3
        y=-165*u*u*t-219*u*t*t-28*t**3
        xs=ledge.x+np.minimum(np.arange(len(ledge.base))*STEP,ledge.width)-item.x
        np.testing.assert_allclose(ledge.base,item.y+np.interp(xs,x,y),atol=.002)
        self.assertGreater(np.ptp(ledge.base),10)
        self.assertGreater(float(ledge.base.min()),item.rect().top()+8)

    def test_rotated_scaled_crown_refreshes_and_upside_down_releases(self):
        scene,item,ledge=self.hat(angle=25,scale=1.4)
        a=math.radians(item.angle)
        xs=ledge.x+np.minimum(np.arange(len(ledge.base))*STEP,ledge.width)
        expected=item.y-44*item.scale*math.cos(a)+(xs-item.x-44*item.scale*math.sin(a))*math.tan(a)
        np.testing.assert_allclose(ledge.base,expected,atol=1e-7)
        self.assertGreater(np.ptp(ledge.base),25)
        ledge.heights.fill(2); mass=self.mass(); oldbase=ledge.base.copy()
        item.x+=2; item.y+=2; item.scale=2; item.set_angle(-25)
        self.world.sync([],1,scene.ledges())
        self.assertEqual(len(ledge.base),len(ledge.heights))
        self.assertEqual(len(ledge.height_cap),len(ledge.heights))
        self.assertGreater(len(ledge.base),len(oldbase))
        self.assertLess(ledge.base[-1],ledge.base[0])
        self.assertAlmostEqual(self.mass(),mass)
        item.set_angle(180)
        self.world.sync([],.05,scene.ledges())
        self.assertNotIn(ledge.id,self.world.ledges)
        self.assertAlmostEqual(self.mass(),mass)
        self.assertAlmostEqual(float(self.world.ledges['floor'].heights.sum()*STEP),mass)
        self.assertFalse(self.world.flakes)
        for kind in ('beanie','santa'):
            scene=Scene(); item=scene.add(kind,500,300); item.set_angle(180)
            self.assertFalse(scene.ledges())

    def test_hat_shake_shrink_and_removal_transfer_silently_to_floor(self):
        for kind in ('tophat','beanie','santa'):
            for action in ('shake','shrink','remove'):
                with self.subTest(kind=kind,action=action):
                    self.setUp(); self.world.running=False
                    scene,item,ledge=self.hat(kind,scale=3)
                    ledge.heights.fill(2)
                    mass=self.mass()
                    floor=self.world.ledges['floor']; floor.visible[:]=False
                    if action=='shake':
                        item.x+=150
                    elif action=='shrink':
                        item.scale=1
                    else:
                        scene.items=[]
                    self.world.sync([],.05,scene.ledges())
                    ground=float(floor.heights.sum()*STEP)
                    self.assertGreater(ground,0)
                    self.assertAlmostEqual(self.mass(),mass,places=7)
                    self.assertFalse(self.world.flakes)
                    if action=='remove':
                        self.assertNotIn(ledge.id,self.world.ledges)
                        self.assertAlmostEqual(ground,mass,places=7)
                    else:
                        self.assertGreater(float(ledge.heights.sum()),0)

    def test_hat_sides_slump_to_floor_without_losing_mass(self):
        for kind in ('tophat','beanie','santa'):
            with self.subTest(kind=kind):
                self.setUp(); self.world.running=False
                _,_,ledge=self.hat(kind)
                ledge.heights.fill(HAT_SNOW_EDGE_CAP)
                mass=self.mass()
                self.world.step(.05)
                self.assertLess(ledge.heights[0],ledge.heights[len(ledge.heights)//2])
                self.assertLess(ledge.heights[-1],ledge.heights[len(ledge.heights)//2])
                ground=float(self.world.ledges['floor'].heights.sum()*STEP)
                self.assertGreater(ground,0)
                self.assertAlmostEqual(ground,mass-float(ledge.heights.sum()*STEP),places=7)
                self.assertFalse(self.world.flakes)
                self.assertAlmostEqual(self.mass(),mass,places=7)
                for _ in range(200): self.world.step(.05)
                self.assertGreater(float(self.world.ledges['floor'].heights.sum()),0)
                self.assertAlmostEqual(self.mass(),mass,places=7)
                self.assertFalse(self.world.flakes)

    def test_hat_caps_large_adds_hidden_transfers_and_old_towers(self):
        self.world.running=False
        _,_,ledge=self.hat('santa')
        self.assertAlmostEqual(ledge.height_cap[0],HAT_SNOW_EDGE_CAP)
        self.assertAlmostEqual(ledge.height_cap[-1],HAT_SNOW_EDGE_CAP)
        self.assertLessEqual(max(ledge.height_cap),HAT_SNOW_CAP)
        for hidden in (False,True):
            before=self.mass()
            leftover=ledge.add(500,800,hidden=hidden)
            self.assertGreater(leftover,0)
            self.assertTrue(np.all(ledge.heights<=ledge.height_cap+1e-9))
            self.world.deposit_floor(500,leftover)
            self.assertAlmostEqual(self.mass()-before,800*STEP)
            self.assertFalse(self.world.flakes)
        # A missed deposit or a saved old tower is shed on the next step.
        ledge.heights+=80; mass=self.mass()
        ground=float(self.world.ledges['floor'].heights.sum()*STEP)
        self.world.step(.05)
        self.assertTrue(np.all(ledge.heights<=ledge.height_cap+1e-9))
        self.assertGreater(float(self.world.ledges['floor'].heights.sum()*STEP),ground)
        self.assertFalse(self.world.flakes)
        self.assertAlmostEqual(self.mass(),mass,places=7)
        for _ in range(240): self.world.step(.05)
        self.assertGreater(float(self.world.ledges['floor'].heights.max()),64)
        self.assertAlmostEqual(self.mass(),mass,places=7)
        self.assertFalse(self.world.flakes)

    def test_hat_plow_overflow_and_profile_scoop(self):
        self.world.running=False
        # A large sloped crown exercises local Y tests far below l.y.
        _,_,ledge=self.hat(angle=45,scale=3)
        ledge.heights[:]=ledge.height_cap
        mass=self.mass(); x=ledge.x+ledge.width*.6
        y=ledge.base_y(ledge.index(x))
        self.assertGreater(abs(y-ledge.y),32)
        self.assertGreater(self.world.plow(x,y,1,8,width=10),0)
        self.assertTrue(np.all(ledge.heights<=ledge.height_cap+1e-9))
        self.assertGreater(float(self.world.ledges['floor'].heights.sum()),0)
        self.assertFalse(any(f.mass for f in self.world.flakes))
        self.assertTrue(any(f.visual for f in self.world.flakes))
        self.assertAlmostEqual(self.mass(),mass,places=7)
        removed=self.world.scoop(x,ledge.surface_y(ledge.index(x)),10,2)
        self.assertGreater(removed,0)
        self.assertAlmostEqual(self.mass()+removed,mass,places=7)

    def test_hat_plow_off_edge_deposits_mass_but_keeps_blade_spray(self):
        for direction in (-1,1):
            with self.subTest(direction=direction):
                self.setUp(); self.world.running=False
                _,_,ledge=self.hat(scale=3)
                ledge.heights[:]=ledge.height_cap
                x=ledge.x+ledge.width/2+direction*(ledge.width/2-10)
                mass=self.mass()
                moved=self.world.plow(x,ledge.base_y(ledge.index(x)),direction,8,width=10)
                self.assertGreater(moved,0)
                self.assertAlmostEqual(float(self.world.ledges['floor'].heights.sum()*STEP),moved)
                self.assertAlmostEqual(self.mass(),mass,places=7)
                self.assertFalse(any(f.mass for f in self.world.flakes))
                self.assertTrue(any(f.visual for f in self.world.flakes))

    def test_fresh_flakes_hit_local_crown_and_overflow_keeps_mass(self):
        _,_,ledge=self.hat(angle=45,scale=3)
        self.world.running=False
        x=ledge.x+ledge.width*.7; i=ledge.index(x)
        self.assertGreater(ledge.base_y(i)-ledge.y,32)
        self.world.wind=0
        self.world.flakes=[Flake(x,ledge.surface_y(i)-4,80,2,0,1)]
        self.world.step(.05)
        self.assertGreater(float(ledge.heights.sum()),0)
        ledge.heights[:]=ledge.height_cap
        x=ledge.x+ledge.width*.5; i=ledge.index(x)
        before=self.mass()
        self.world.flakes=[Flake(x,ledge.surface_y(i)-4,80,2,0,1)]
        self.world.step(.05)
        self.assertTrue(np.all(ledge.heights<=ledge.height_cap+1e-9))
        self.assertGreater(float(self.world.ledges['floor'].heights.sum()),0)
        self.assertFalse(self.world.flakes)
        self.assertAlmostEqual(self.mass()-before,(.8+2*.55)*STEP,places=7)

    def test_hat_powder_is_capped_and_excess_falls(self):
        _,_,ledge=self.hat()
        ledge.heights[:]=ledge.height_cap
        self.world.spawn_credit=-100
        xs=np.arange(len(ledge.heights))*STEP; dt=.05
        texture=1+.3*np.sin(xs*.027+dt*.05)+.15*np.sin(xs*.11)
        incoming=float((texture*dt*(.07+.33*self.world.intensity)).sum()*STEP)
        # Isolate powder on the hat from floor powder and fresh flakes.
        floor=self.world.ledges['floor']; floor.visible[:]=False
        mass=self.mass(); self.world.step(dt)
        self.assertTrue(np.all(ledge.heights<=ledge.height_cap+1e-9))
        self.assertAlmostEqual(self.mass()-mass,incoming,places=7)
        self.assertGreater(float(floor.heights.sum()),0)
        self.assertFalse(self.world.flakes)

    def test_plain_decorative_head_keeps_legacy_caps_and_closed_ends(self):
        self.world.sync([],.05,[('head',400,200,28)])
        ledge=self.world.ledges['head']; ledge.heights.fill(15)
        self.assertIsNone(ledge.base)
        self.assertIsNone(ledge.height_cap)
        self.assertFalse(ledge.slump_ends)
        self.assertEqual(ledge.slump(.05),(0,0))
        np.testing.assert_allclose(ledge.heights,15)
        self.world.running=False
        self.world.step(.05)
        self.assertFalse(self.world.flakes)
        self.assertEqual(float(self.world.ledges['floor'].heights.sum()),0)

    def test_real_stacking_and_panel_floor(self):
        low=WindowInfo('low',100,300,500,300)
        high=WindowInfo('high',280,200,400,400)
        dock=WindowInfo('dock',0,770,1000,30,panel=True)
        self.world.sync([low,high,dock],.067)
        l=self.world.ledges['low']
        self.assertTrue(l.visible[l.index(150)])
        self.assertFalse(l.visible[l.index(350)])
        self.assertEqual(self.world.floor_y,770)
        self.assertNotIn('dock',self.world.ledges)

    def test_slow_motion_keeps_snow_shake_sheds_it(self):
        w=WindowInfo('a',100,300,400,300)
        self.world.sync([w],.067)
        self.world.ledges['a'].heights.fill(25)
        mass=self.mass()
        self.world.sync([WindowInfo('a',102,300,400,300)],.067)
        self.assertAlmostEqual(float(self.world.ledges['a'].heights.mean()),25)
        self.world.sync([WindowInfo('a',232,290,400,300)],.067)
        self.assertLess(float(self.world.ledges['a'].heights.mean()),10)
        self.assertTrue(any(f.chunk for f in self.world.flakes))
        self.assertAlmostEqual(self.mass(),mass,places=7)

    def test_shrink_and_close_emit_snow(self):
        self.world.sync([WindowInfo('a',100,300,500,300)],.067)
        self.world.ledges['a'].heights.fill(25)
        mass=self.mass()
        self.world.sync([WindowInfo('a',100,300,200,300)],.067)
        self.assertGreater(len(self.world.flakes),0)
        self.assertAlmostEqual(self.mass(),mass,places=7)
        n=len(self.world.flakes)
        self.world.sync([],.067)
        self.assertNotIn('a',self.world.ledges)
        self.assertGreater(len(self.world.flakes),n)
        self.assertAlmostEqual(self.mass(),mass,places=7)

    def test_window_sides_slump_into_ground_without_losing_mass(self):
        self.world.running=False
        self.world.sync([WindowInfo('a',100,300,400,300)],.067)
        ledge=self.world.ledges['a']; ledge.heights.fill(95)
        mass=self.mass(); initial=float(ledge.heights.sum()*STEP)
        self.world.step(.05)
        self.assertTrue(any(f.mass>0 for f in self.world.flakes))
        for _ in range(239): self.world.step(.05)
        self.assertLess(ledge.heights[0],40)
        self.assertLess(ledge.heights[-1],40)
        self.assertGreater(ledge.heights[len(ledge.heights)//2],90)
        self.assertLess(float(ledge.heights.sum()*STEP),initial)
        self.assertGreater(float(self.world.ledges['floor'].heights.sum()),0)
        self.assertAlmostEqual(self.mass(),mass,places=7)

    def test_window_slump_is_fine_and_stays_close_to_both_edges(self):
        self.assertEqual(WINDOW_SLUMP_SIZE_RANGES,((.8,1.6),))
        self.assertEqual((WINDOW_SLUMP_SPREAD,WINDOW_SLUMP_SCATTER,WINDOW_SLUMP_VX),(4,20,8))
        world=self.world; world.running=False; world.wind=0
        world.sync([WindowInfo('page',100,300,400,300)],.067)
        ledge=world.ledges['page']; ledge.heights.fill(30)
        before=self.mass()
        with patch.object(world,'emit',wraps=world.emit) as emit:
            world.step(.05)
        self.assertEqual(emit.call_count,2)
        self.assertEqual(len(world.flakes),2)
        for call,flake,x,vx in zip(emit.call_args_list,world.flakes,(97,503),(-8,8)):
            self.assertEqual(call.args,(x,ledge.surface_y(0 if vx<0 else -1),1,vx))
            self.assertEqual(call.kwargs,dict(mass=flake.mass,merge=True,
                                             size_ranges=((.8,1.6),),spread=4,scatter=20))
            self.assertTrue(flake.chunk and not flake.visual)
            self.assertGreater(flake.mass,0)
            self.assertTrue(.8<=flake.size<=1.6)
            self.assertLessEqual(abs(flake.x-x),4)
            self.assertLessEqual(abs(flake.vx),28)  # Former +/-18 plus scatter=80 reached 98.
            self.assertTrue(-45<=flake.speed<=20)  # No added upward burst.
        self.assertAlmostEqual(self.mass(),before,places=7)
        # Follow the actual emitted grains without introducing further slumps.
        motion=SnowWorld(1000,800); motion.running=False; motion.wind=0
        motion.flakes=[replace(f) for f in world.flakes]
        origins=[f.x for f in motion.flakes]
        for _ in range(20): motion.step(.05)
        self.assertEqual(len(motion.flakes),2)
        self.assertTrue(all(abs(f.x-x)<40 for f,x in zip(motion.flakes,origins)))

    def test_window_release_keeps_original_dump_parameters(self):
        world=self.world; world.running=False
        world.sync([WindowInfo('page',100,300,400,300)],.067)
        ledge=world.ledges['page']; ledge.heights.fill(30)
        before=self.mass()
        with patch.object(world,'emit',wraps=world.emit) as emit:
            world.sync([],.067)
        self.assertTrue(emit.call_count)
        self.assertTrue(all(set(call.kwargs)=={'mass'} for call in emit.call_args_list))
        self.assertTrue(all(2<=f.size<=5 for f in world.flakes))
        self.assertAlmostEqual(self.mass(),before,places=7)

    def test_window_middle_grows_above_old_cap(self):
        self.world.sync([WindowInfo('a',100,300,400,300)],.067)
        ledge=self.world.ledges['a']; ledge.heights.fill(95)
        middle=len(ledge.heights)//2
        for _ in range(100):
            ledge.add(300,1)
            self.world.step(.05)
        self.assertGreater(ledge.heights[middle],100)
        self.assertGreater(ledge.heights[middle],max(ledge.heights[0],ledge.heights[-1])*2)

    def test_window_close_falls_to_ground_and_conserves_mass(self):
        self.world.running=False
        self.world.sync([WindowInfo('a',100,300,400,300)],.067)
        self.world.ledges['a'].heights[:]=np.linspace(3,45,len(self.world.ledges['a'].heights))
        floor=self.world.ledges['floor']; floor.heights.fill(10)
        ground=float(floor.heights.sum()*STEP); mass=self.mass()
        self.world.sync([],.067)
        self.assertNotIn('a',self.world.ledges)
        self.assertAlmostEqual(self.mass(),mass,places=7)
        for _ in range(160): self.world.step(.05)
        self.assertFalse(self.world.flakes)
        self.assertGreater(float(floor.heights.sum()*STEP),ground)
        self.assertAlmostEqual(float(floor.heights.sum()*STEP),mass,places=7)

    def test_culled_or_offscreen_chunks_still_reach_ground(self):
        self.world.running=False
        floor=self.world.ledges['floor']; floor.visible[:]=False
        for _ in range(16): self.world.emit(-200,200,75,mass=750)
        self.assertLessEqual(len(self.world.flakes),1100)
        self.assertAlmostEqual(self.mass(),12000,places=7)
        for _ in range(160): self.world.step(.05)
        self.assertFalse(self.world.flakes)
        self.assertAlmostEqual(float(floor.heights.sum()*STEP),12000,places=7)

    def test_under_window_snowman_clears_content_and_follows_window(self):
        scene=Scene(); w=WindowInfo('a',100,250,400,200)
        snowman=scene.add('snowman',300,798,.8)
        hat=next(i for i in scene.items if i.kind=='tophat')
        scene.sync([w])
        self.assertTrue(scene.place_snowman_under(hat,w))
        self.assertEqual(snowman.window,w.id)
        self.assertGreaterEqual(snowman.y-240*snowman.scale,w.bottom)
        self.assertTrue(all(i.rect().top()>=w.bottom for i in [snowman]+scene.descendants(snowman.id)))
        self.assertNotEqual(snowman.y,w.y-2)
        x,y=snowman.x,snowman.y
        moved=WindowInfo('a',140,280,400,200)
        scene.sync([moved])
        self.assertEqual((snowman.x,snowman.y),(x+40,y+30))
        self.assertTrue(all(i.rect().top()>=moved.bottom for i in [snowman]+scene.descendants(snowman.id)))

    def test_under_window_target_prefers_bottom_just_above_snowman(self):
        scene=Scene(); snowman=scene.add('snowman',300,798)
        near=WindowInfo('near',100,300,400,250)
        scene.sync([WindowInfo('high',100,100,400,200),near,
                    WindowInfo('overlap',100,400,400,250),WindowInfo('aside',700,300,200,250)])
        self.assertEqual(scene.window_below_target(snowman),near)

    def test_scoop_and_plow_conserve_mass_inside_ledge(self):
        floor=self.world.ledges['floor']; floor.heights.fill(15)
        before=float(floor.heights.sum()*6)
        mass=self.world.scoop(500,790,30,10)
        self.assertGreater(mass,0)
        self.assertAlmostEqual(before-float(floor.heights.sum()*6),mass,places=5)
        before=float(floor.heights.sum())
        self.world.plow(300,798,1,6)
        self.assertLess(floor.heights[floor.index(300)],15)
        self.assertGreater(floor.heights[floor.index(342)],15)
        self.assertAlmostEqual(float(floor.heights.sum()),before,places=4)

    def test_plow_spray_starts_ahead_of_blade_and_never_deposits_mass(self):
        for direction in (-1,1):
            with self.subTest(direction=direction):
                world=SnowWorld(1000,800); world.running=False
                floor=world.ledges['floor']; floor.heights.fill(15)
                before=float(floor.heights.sum()*STEP)
                # Match the auto plow's blade-relative scoop position and width.
                x=500+direction*48
                mass=world.plow(x,world.floor_y,direction,direction*6,26)
                self.assertGreater(mass,0)
                self.assertAlmostEqual(float(floor.heights.sum()*STEP),before)
                self.assertTrue(world.flakes)
                sizes=[f.size for f in world.flakes]
                self.assertTrue(all(.6<=size<=2.3 for size in sizes))
                for low,high in ((.6,1.0),(1.1,1.6),(1.7,2.3)):
                    self.assertTrue(any(low<=size<=high for size in sizes))
                for flake in world.flakes:
                    self.assertTrue(flake.visual and flake.chunk)
                    self.assertEqual(flake.mass,0)
                    self.assertGreater(direction*(flake.x-(500+direction*72)),0)
                    self.assertLess(direction*(flake.x-(500+direction*72)),12)
                    self.assertLess(flake.y,world.floor_y-12)
                    self.assertGreater(direction*flake.vx,0)
                    self.assertLess(flake.speed,0)
                for _ in range(80): world.step(.05)
                self.assertFalse(world.flakes,'Spray should be a short-lived burst')
                self.assertAlmostEqual(float(floor.heights.sum()*STEP),before)

    def test_plow_spray_emit_parameters_and_count_are_unchanged(self):
        for direction in (-1,1):
            with self.subTest(direction=direction):
                world=SnowWorld(1000,800); world.ledges['floor'].heights.fill(15)
                width=26; distance=direction*6; x=500+direction*48
                with patch.object(world,'emit',wraps=world.emit) as emit:
                    mass=world.plow(x,world.floor_y,direction,distance,width)
                emit.assert_called_once_with(
                    x+direction*width*1.15,world.floor_y-width*.6,
                    max(3,min(18,1+mass/90+abs(distance)*.5)),
                    direction*(90+min(160,abs(distance)*12)),
                    visual=True,spread=width*.08,upward=85,scatter=35,
                    size_ranges=((.6,1.0),(1.1,1.6),(1.7,2.3)))
                self.assertTrue(all(f.visual and f.mass==0 for f in world.flakes))

    def test_plow_spray_requires_snow_and_nonzero_travel(self):
        world=self.world; floor=world.ledges['floor']
        self.assertEqual(world.plow(300,798,1,8),0)
        self.assertFalse(world.flakes)
        floor.heights.fill(20); before=self.mass()
        self.assertEqual(world.plow(300,798,1,0),0)
        self.assertFalse(world.flakes)
        self.assertEqual(self.mass(),before)
        floor.visible[:]=False
        self.assertEqual(world.plow(300,798,1,8),0)
        self.assertFalse(world.flakes)

    def test_plow_spray_scales_with_snow_and_travel(self):
        def burst(height,distance):
            world=SnowWorld(1000,800)
            world.ledges['floor'].heights.fill(height)
            world.plow(500,798,1,distance)
            return [f for f in world.flakes if f.visual]
        self.assertGreater(len(burst(25,8)),len(burst(.2,8)))
        slow=burst(25,1); fast=burst(25,12)
        self.assertGreater(len(fast),len(slow))
        self.assertGreater(min(f.vx for f in fast),max(f.vx for f in slow))

    def test_plow_off_ledge_keeps_mass_carrying_snow_with_visual_spray(self):
        self.world.running=False
        self.world.sync([WindowInfo('a',100,300,400,250)],.067)
        self.world.ledges['a'].heights.fill(15)
        before=self.mass()
        self.assertGreater(self.world.plow(490,300,1,8),0)
        self.assertTrue(any(f.mass>0 and not f.visual for f in self.world.flakes))
        self.assertTrue(any(f.visual and f.mass==0 for f in self.world.flakes))
        self.assertTrue(all(2<=f.size<=5 for f in self.world.flakes if f.mass))
        self.assertAlmostEqual(self.mass(),before)
        for _ in range(100): self.world.step(.05)
        self.assertAlmostEqual(self.mass(),before)

    def assert_balls_separated(self,scene,balls):
        self.assertEqual(sum(i.kind=='ball' for i in scene.items),len(balls))
        for j,a in enumerate(balls):
            self.assertFalse(a.parent)
            self.assertTrue(all(math.isfinite(v) for v in (a.x,a.y,a.vx,a.vy)))
            for b in balls[j+1:]:
                ax,ay=scene.ball_center(a); bx,by=scene.ball_center(b)
                self.assertGreaterEqual(math.hypot(bx-ax,by-ay),
                                        scene.ball_radius(a)+scene.ball_radius(b)-.02)

    def test_user_balls_have_no_snow_ledges_but_windows_floor_and_hats_do(self):
        scene=Scene(); ball=scene.add('ball',600,798)
        snowman=scene.add('snowman',800,798)
        hat=next(i for i in scene.items if i.kind=='tophat')
        window=WindowInfo('page',100,300,300,200)
        # Simulate an old ball cap: removal releases its existing mass.
        self.world.sync([window],.05,[('deco:'+ball.id,583,723,34)])
        self.world.ledges['deco:'+ball.id].heights.fill(12)
        mass=self.mass()
        self.world.sync([window],.05,scene.ledges())
        self.assertNotIn('deco:'+ball.id,self.world.ledges)
        self.assertFalse(any(l.decorative and abs(l.y-723)<1 for l in self.world.ledges.values()))
        self.assertAlmostEqual(self.mass(),mass)
        self.assertIn('deco:'+hat.id,self.world.ledges)
        for key,x in (('floor',500),('page',200)):
            ledge=self.world.ledges[key]; ledge.add(x,8)
            self.assertGreater(float(ledge.heights.sum()),0)
        scene.remove(hat.id)
        self.world.sync([window],.05,scene.ledges())
        self.assertIn('deco:'+snowman.id,self.world.ledges)
        self.assertNotIn('deco:'+ball.id,self.world.ledges)

    def test_pinned_ball_skips_gravity_growth_and_auto_manual_plow(self):
        for direction in (-1,1):
            scene=Scene(); floor=self.world.floor_y
            fixed=scene.add('ball',500,floor,.5); scene.set_pinned(fixed,True)
            airborne=scene.add('ball',700,450,.5); scene.set_pinned(airborne,True)
            fixed.vx=airborne.vy=600
            x=lambda v:500+direction*v
            free=scene.add('ball',x(-70),floor,.5)
            plow=scene.add('plow',x(-170),floor,direction=direction)
            positions=[(b.x,b.y,b.scale) for b in (fixed,airborne)]
            for _ in range(80): scene.step(.05,self.world)
            self.assertEqual([(b.x,b.y,b.scale) for b in (fixed,airborne)],positions)
            self.assertEqual((fixed.vx,fixed.vy,airborne.vx,airborne.vy),(0,0,0,0))
            self.assertNotEqual(free.x,x(-70))
            # A large manual sweep also leaves pinned snow untouched.
            oldx=plow.x; plow.x=x(200)
            scene.push_plow_balls(plow,oldx,plow.id,self.world)
            self.assertEqual([(b.x,b.y,b.scale) for b in (fixed,airborne)],positions)
            self.assert_visible_balls(scene,self.world,[fixed,airborne,free])

    def test_fling_and_chain_contacts_pass_through_pin_then_unpin_collides(self):
        for direction in (-1,1):
            scene=Scene(); floor=self.world.floor_y
            balls=[scene.add('ball',500+direction*x,floor,.5) for x in (-120,-80,0)]
            fixed=balls[-1]; scene.set_pinned(fixed,True)
            balls[0].vx=direction*700
            overlaps=False
            for _ in range(100):
                scene.step(.016,self.world)
                self.assertEqual((fixed.x,fixed.y),(500,floor))
                self.assertGreaterEqual(abs(balls[1].x-balls[0].x),40-.02)
                overlaps|=any(abs(b.x-fixed.x)<40 for b in balls[:-1])
            self.assertTrue(overlaps)
            self.assertTrue(any(direction*(b.x-fixed.x)>0 for b in balls[:-1]))
            balls[0].x=500-direction*60; balls[1].x=500-direction*20
            for b in balls: b.vx=b.vy=0
            scene.set_pinned(fixed,False)
            scene.resolve_ball_collisions(world=self.world)
            self.assert_balls_separated(scene,balls)
            self.assertGreater(direction*(fixed.x-500),0)
            before=fixed.x
            plow=scene.add('plow',500-direction*112,floor)
            oldx=plow.x; plow.x+=direction*12
            scene.push_plow_balls(plow,oldx,plow.id,self.world)
            self.assertGreater(direction*(fixed.x-before),0)
            scene.drop(fixed,self.world,direction*400)
            self.assertEqual(fixed.vx,direction*400)
            before=fixed.x; scene.step(.016,self.world)
            self.assertNotEqual(fixed.x,before)

    def test_two_pinned_or_pinned_and_held_overlap_without_division(self):
        scene=Scene(); a=scene.add('ball',400,700); b=scene.add('ball',400,700)
        scene.set_pinned(a,True); scene.set_pinned(b,True)
        scene.resolve_ball_collisions(world=self.world)
        self.assertEqual((a.x,a.y,b.x,b.y),(400,700,400,700))
        scene.set_pinned(b,False)
        scene.resolve_ball_collisions(b.id,world=self.world)
        self.assertEqual((a.x,a.y,b.x,b.y),(400,700,400,700))
        # Holding a pinned ball cannot push a movable neighbour either.
        b.x=460
        scene.resolve_ball_collisions(a.id,world=self.world)
        self.assertEqual((a.x,a.y),(400,700))
        self.assertEqual((b.x,b.y),(460,700))
        scene.set_pinned(a,False)
        scene.resolve_ball_collisions(world=self.world)
        self.assert_balls_separated(scene,[a,b])

    def test_free_and_pinned_balls_stack_on_pinned_ball_or_snowman(self):
        for kind in ('ball','snowman'):
            for pinned in (False,True):
                with self.subTest(parent=kind,pinned=pinned):
                    scene=Scene(); parent=scene.add(kind,400,750)
                    if kind=='ball': scene.set_pinned(parent,True)
                    child=scene.add('ball',405,parent.rect().top()+5,.5)
                    scene.set_pinned(child,pinned)
                    child.vx=200; child.vy=100
                    scene.drop(child,self.world,700)
                    self.assertEqual(child.parent,parent.id)
                    self.assertEqual(child.pinned,pinned)
                    self.assertEqual((child.vx,child.vy),(0,0))
                    before=(child.x,child.y)
                    parent.x+=30; parent.y-=20; scene.update_children()
                    self.assertEqual((child.x,child.y),(before[0]+30,before[1]-20))

    def test_plow_free_ball_can_overlap_pin_without_moving_pin(self):
        for direction in (-1,1):
            scene=Scene(); floor=self.world.floor_y
            fixed=scene.add('ball',500,floor,.5); scene.set_pinned(fixed,True)
            free=scene.add('ball',500-direction*60,floor,.5)
            plow=scene.add('plow',500-direction*150,floor)
            oldx=plow.x; plow.x=500-direction*85
            scene.push_plow_balls(plow,oldx,plow.id,self.world)
            self.assertEqual((fixed.x,fixed.y),(500,floor))
            self.assertLess(abs(free.x-fixed.x),40)
            scene.set_pinned(fixed,False)
            scene.resolve_ball_collisions(world=self.world)
            self.assert_balls_separated(scene,[fixed,free])

    def test_pin_detaches_world_position_and_drop_cannot_bind_or_fling(self):
        scene=Scene(); parent=scene.add('ball',400,798)
        child=scene.add('ball',400,725,.65); scene.attach(child,parent)
        scene.set_pinned(child,True)
        self.assertFalse(child.parent or child.window)
        parent.x+=100; scene.update_children()
        self.assertEqual((child.x,child.y),(400,725))
        window=WindowInfo('page',100,300,500,200); scene.sync([window])
        scene.bind(child,window); scene.set_pinned(child,True)
        scene.sync([WindowInfo('page',200,400,500,200)])
        self.assertEqual((child.x,child.y),(400,725))
        child.x=300; child.y=400
        scene.drop(child,self.world,700)
        self.assertFalse(child.parent or child.window)
        self.assertEqual((child.x,child.y,child.vx,child.vy),(300,400,0,0))
        child.x=-900; child.y=1000
        scene.drop(child,self.world,-700)
        self.assertEqual((child.x,child.y),(26,self.world.floor_y))
        # Free balls retain the existing stacking behavior on a fixed parent.
        head=scene.add('ball',child.x,child.rect().top()+5,.3)
        scene.drop(head,self.world)
        self.assertEqual(head.parent,child.id)

    def test_ball_circle_drag_pushes_front_without_moving_held_ball(self):
        for direction in (-1,1):
            with self.subTest(direction=direction):
                scene=Scene(); rear=scene.add('ball',400,798)
                front=scene.add('ball',400+direction*65,798)
                scene.resolve_ball_collisions(rear.id)
                self.assertEqual((rear.x,rear.y),(400,798))
                self.assertGreater(direction*(front.x-(400+direction*65)),0)
                self.assert_balls_separated(scene,[rear,front])

    def test_ball_drag_pushes_three_ball_chain_in_any_item_order(self):
        for reverse in (False,True):
            with self.subTest(reverse=reverse):
                scene=Scene()
                balls=[scene.add('ball',x,798) for x in (300,380,460)]
                if reverse: scene.items.reverse()
                balls[0].x=340
                scene.resolve_ball_collisions(balls[0].id,(300,798),self.world)
                self.assertEqual(balls[0].x,340)
                self.assertGreater(balls[1].x,419.98)
                self.assertGreater(balls[2].x,499.98)
                self.assert_balls_separated(scene,balls)

    def test_fast_drag_cannot_skip_over_ball(self):
        scene=Scene(); rear=scene.add('ball',200,798,.3)
        front=scene.add('ball',320,798,.3)
        rear.x=500
        scene.resolve_ball_collisions(rear.id,(200,798),self.world)
        self.assertEqual(rear.x,500)
        self.assertGreater(front.x,523.98)
        self.assert_balls_separated(scene,[rear,front])

    def test_circle_shape_ignores_overlapping_box_corners_and_uses_scale(self):
        scene=Scene(); a=scene.add('ball',300,500); b=scene.add('ball',370,570)
        self.assertTrue(a.rect().intersects(b.rect()))
        scene.resolve_ball_collisions(a.id)
        self.assertEqual((b.x,b.y),(370,570))
        a.scale=.5; a.x=500; a.y=600
        b.scale=1.5; b.x=550; b.y=638  # Both visible centers at y=581.
        self.assertEqual(scene.ball_center(a),(500,581))
        self.assertEqual(scene.ball_radius(a),20)
        scene.resolve_ball_collisions(a.id)
        self.assertAlmostEqual(b.x,580)
        self.assert_balls_separated(scene,[a,b])

    def test_fling_pushes_resting_chain_and_stays_stable(self):
        scene=Scene(); balls=[scene.add('ball',x,798,.3) for x in (200,224,248)]
        balls[0].vx=700
        for _ in range(120):
            scene.step(.05,self.world)
            self.assert_balls_separated(scene,balls)
        self.assertGreater(balls[1].x,224)
        self.assertGreater(balls[2].x,248)

    def test_coincident_balls_separate_without_deletion(self):
        scene=Scene(); balls=[scene.add('ball',400,798) for _ in range(3)]
        scene.resolve_ball_collisions(balls[0].id,world=self.world)
        self.assertEqual((balls[0].x,balls[0].y),(400,798))
        self.assert_balls_separated(scene,balls)

    def test_live_drag_on_top_still_stacks_but_small_side_contact_does_not(self):
        scene=Scene(); base=scene.add('ball',500,798)
        head=scene.add('ball',503,725,.65)
        scene.resolve_ball_collisions(head.id,world=self.world)
        self.assertEqual((base.x,base.y),(500,798))
        scene.drop(head,self.world)
        self.assertEqual(head.parent,base.id)
        positions=[(i.x,i.y) for i in (base,head)]
        scene.step(.016,self.world)
        self.assertEqual([(i.x,i.y) for i in (base,head)],positions)
        small=scene.add('ball',100,798,.3); other=scene.add('ball',123,798,.3)
        scene.resolve_ball_collisions(small.id,world=self.world)
        scene.drop(small,self.world)
        self.assertFalse(small.parent)
        self.assertFalse(other.parent)

    def test_auto_plow_pushes_ball_chain_with_blade_and_sprays_only_on_snow(self):
        for direction in (-1,1):
            with self.subTest(direction=direction):
                world=SnowWorld(1000,800); scene=Scene()
                plow=scene.add('plow',500,798,direction=direction)
                balls=[scene.add('ball',500+direction*x,798) for x in (112,192)]
                scene.step(.05,world)
                self.assertGreater(direction*(balls[0].x-(500+direction*112)),0)
                self.assertGreater(direction*(balls[1].x-(500+direction*192)),0)
                self.assert_balls_separated(scene,balls)
                self.assertFalse(world.flakes)
                world.ledges['floor'].heights.fill(15)
                scene.step(.05,world)
                self.assertTrue(any(f.visual for f in world.flakes))

    def assert_visible_balls(self,scene,world,balls):
        for ball in balls:
            self.assertIn(ball,scene.items)
            self.assertEqual(ball.kind,'ball')
            self.assertFalse(ball.parent or ball.window)
            self.assertTrue(all(math.isfinite(v) for v in (ball.x,ball.y,ball.vx,ball.vy,ball.scale)))
            self.assertGreater(ball.scale,.2)
            self.assertGreaterEqual(ball.x,40*ball.scale)
            self.assertLessEqual(ball.x,world.width-40*ball.scale)
            self.assertLessEqual(ball.y,world.floor_y)

    def test_auto_plow_balls_stay_visible_after_narrow_world_turnarounds(self):
        for direction in (-1,1):
            for count in (1,3):
                with self.subTest(direction=direction,count=count):
                    world=SnowWorld(400,800); world.running=False
                    scene=Scene(); x=lambda v:v if direction==1 else 400-v
                    plow=scene.add('plow',x(130),world.floor_y,direction=direction)
                    scale=1 if count==1 else .65
                    balls=[scene.add('ball',x(202+40*scale+j*80*scale),world.floor_y,scale) for j in range(count)]
                    original=balls[0].x; reversed_once=False
                    for step in range(600):
                        scene.step(.05,world); world.step(.05)
                        reversed_once|=plow.params['direction']!=direction
                        self.assert_visible_balls(scene,world,balls)
                        self.assert_balls_separated(scene,balls)
                        self.assertFalse(world.flakes,'Pushed balls must not become particles')
                        if step==0: self.assertGreater(direction*(balls[0].x-original),0)
                    self.assertTrue(reversed_once)

    def test_window_bound_plow_also_keeps_free_balls_in_screen(self):
        for direction in (-1,1):
            with self.subTest(direction=direction):
                world=SnowWorld(400,800); world.running=False
                window=WindowInfo('ledge',0,500,400,200)
                world.sync([window],.05)
                scene=Scene(); scene.sync([window])
                x=lambda v:v if direction==1 else 400-v
                plow=scene.add('plow',x(130),window.y,direction=direction)
                scene.bind(plow,window)
                balls=[scene.add('ball',x(228+j*52),window.y,.65) for j in range(3)]
                for _ in range(400):
                    scene.step(.05,world); world.step(.05)
                    self.assert_visible_balls(scene,world,balls)
                self.assertEqual(plow.window,window.id)

    def test_manual_plow_can_sweep_chain_past_both_screen_edges(self):
        for direction in (-1,1):
            with self.subTest(direction=direction):
                world=SnowWorld(400,800); world.running=False
                scene=Scene(); scene.auto_plow=False
                x=lambda v:v if direction==1 else 400-v
                plow=scene.add('plow',x(100),world.floor_y)
                balls=[scene.add('ball',x(v),world.floor_y) for v in (212,292)]
                oldx=plow.x; plow.x=x(550)
                scene.push_plow_balls(plow,oldx,plow.id,world)
                self.assert_visible_balls(scene,world,balls)
                for _ in range(200):
                    scene.step(.05,world); world.step(.05)
                    self.assert_visible_balls(scene,world,balls)
                    self.assert_balls_separated(scene,balls)
                self.assertFalse(world.flakes)

    def test_resting_out_of_bounds_balls_are_recovered_without_motion(self):
        world=SnowWorld(400,800); scene=Scene()
        balls=[scene.add('ball',x,world.floor_y) for x in (-22,422)]
        scene.step(.05,world)
        self.assert_visible_balls(scene,world,balls)
        self.assertEqual([b.x for b in balls],[40,360])
        self.assertTrue(all(b.vx==0 and b.vy==0 for b in balls))

    def test_edge_contacts_keep_held_ball_and_attached_items_unchanged(self):
        world=SnowWorld(400,800); scene=Scene()
        held=scene.add('ball',405,world.floor_y)
        free=scene.add('ball',350,world.floor_y)
        stacked=scene.add('ball',held.x,held.y-70,.65); scene.attach(stacked,held)
        bound=scene.add('ball',420,300); bound.window='client'
        tree=scene.add('tree',420,world.floor_y)
        scene.step(.05,world,held.id)
        self.assertEqual((held.x,held.y),(405,world.floor_y))
        self.assertEqual(stacked.parent,held.id)
        self.assertEqual((bound.x,bound.window),(420,'client'))
        self.assertEqual(tree.x,420)
        self.assert_visible_balls(scene,world,[free])

    def test_flake_cap_never_culls_scene_balls(self):
        world=SnowWorld(400,800); world.running=False
        scene=Scene(); plow=scene.add('plow',100,world.floor_y)
        ball=scene.add('ball',212,world.floor_y)
        plow.x=350; scene.push_plow_balls(plow,100,world=world)
        for _ in range(16): world.emit(200,200,75,mass=750)
        self.assertEqual(len(world.flakes),1100)
        for _ in range(160):
            scene.step(.05,world,plow.id); world.step(.05)
            self.assert_visible_balls(scene,world,[ball])

    def test_slump_conserves_volume_and_caps_particles(self):
        floor=self.world.ledges['floor']; floor.add(500,45)
        mass=floor.heights.sum()
        for _ in range(20): floor.slump(.016)
        self.assertAlmostEqual(float(floor.heights.sum()),float(mass),places=4)
        self.world.intensity=1
        for _ in range(1200): self.world.step(.05)
        self.assertLessEqual(len(self.world.flakes),790)
        self.assertTrue(np.isfinite(floor.heights).all())

    def test_effect_flakes_do_not_consume_sky_quota(self):
        for effect in ('visual','chunk','mixed'):
            for almost_full in (False,True):
                with self.subTest(effect=effect,almost_full=almost_full):
                    world=SnowWorld(1000,800); world.intensity=.1
                    cap=int(90+700*world.intensity)
                    world.flakes=[Flake(500,200,0,1,0,2,
                                        visual=effect=='visual' or (effect=='mixed' and i%2==0),
                                        chunk=effect=='chunk' or (effect=='mixed' and i%2==1))
                                  for i in range(cap+20)]
                    before=cap-1 if almost_full else 0
                    world.flakes.extend(Flake(500,100,0,1,0,0) for _ in range(before))
                    self.assertGreater(len(world.flakes),cap)
                    world.spawn_credit=3
                    world.step(.016)
                    sky=[f for f in world.flakes if not f.visual and not f.chunk]
                    self.assertGreater(len(sky),before)
                    self.assertLessEqual(len(sky),cap)
                    fresh=[f for f in sky if f.y<0]
                    self.assertEqual(len(fresh),len(sky)-before)
                    self.assertTrue(all(-40<=f.y<=-8+.016*95 for f in fresh))

    def test_ball_stack_and_accessory_follow_scale(self):
        scene=Scene(); base=scene.add('ball',500,798)
        head=scene.add('ball',503,725,.65)
        scene.drop(head,self.world)
        self.assertEqual(head.parent,base.id)
        hat=scene.add('santa',head.x,head.rect().top()+5,.7)
        scene.drop(hat,self.world)
        self.assertEqual(hat.parent,head.id)
        base.x+=100; base.scale=1.4; scene.update_children()
        self.assertAlmostEqual(head.x,base.x+head.offset_x*base.scale)
        self.assertAlmostEqual(hat.scale,head.scale*hat.params['_relative_scale'])

    def test_lights_follow_resize_and_detach_on_close(self):
        scene=Scene(); w=WindowInfo('a',100,300,450,260)
        light=scene.add('lights',100,296,layout='around')
        scene.bind(light,w)
        scene.sync([WindowInfo('a',220,320,650,300)])
        self.assertEqual((light.x,light.y),(220,316))
        self.assertEqual(light.params['width'],650)
        self.assertEqual(light.params['height'],300)
        scene.sync([])
        self.assertEqual(light.window,'')
        self.assertEqual(light.x,220)


if __name__=='__main__': unittest.main()
