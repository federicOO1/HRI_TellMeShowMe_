from setuptools import find_packages, setup

package_name = "hrai_social"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["tests"]),
    # the recorded LLM answers and the HuRIC requests of experiment 6
    package_data={"hrai_social.reasoning": ["llm_cache.json"],
                  "hrai_social.validation": ["huric_requests.json"]},
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="HRAI team",
    maintainer_email="todo@example.com",
    description="Social layer for the HRAI TIAGo home assistant",
    license="TODO",
    tests_require=["pytest"],
    entry_points={"console_scripts": [
        "social_node = hrai_social.ros.node:main",
        "tablet = hrai_social.ros.tablet:main",
    ]},
)
