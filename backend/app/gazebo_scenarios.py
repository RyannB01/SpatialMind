"""Disclosed hazard inputs shared by the all-room Gazebo suite builder."""
PRESETS={
    'mild':{'earthquake':{'acceleration':.2},'fire':{'duration':60,'heat_power':150000},
            'flood':{'duration':20,'water_level':.3,'outside_water_level':.3,'flow_speed':.2}},
    'moderate':{'earthquake':{'acceleration':.6},'fire':{'duration':180,'heat_power':500000},
                'flood':{'duration':30,'water_level':1.,'outside_water_level':1.5,'flow_speed':.6}},
    'strong':{'earthquake':{'acceleration':1.1},'fire':{'duration':300,'heat_power':1000000},
              'flood':{'duration':30,'water_level':1.,'outside_water_level':2.,'flow_speed':.8}}}
